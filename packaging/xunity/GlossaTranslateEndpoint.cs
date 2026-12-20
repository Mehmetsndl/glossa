// Glossa çevirmen eklentisi (XUnity.AutoTranslator için)
//
// XUnity'nin hazır "CustomTranslate" ucu her metni ayrı bir istekle sorar. Bu eklenti kuyrukta
// biriken metinleri tek istekte (varsayılan 40'a kadar) Glossa'nın yerel sunucusuna yollar;
// Glossa da hepsini yapay zekâya tek seferde çevirtir. Daha hızlı ve daha az istek harcar.
//
// İstek: POST <Url>  gövde: her satırda bir metin (UTF-8, base64)
// Yanıt: aynı sırayla her satırda bir çeviri (UTF-8, base64)

using System;
using System.Collections;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using XUnity.AutoTranslator.Plugin.Core.Endpoints;
using XUnity.AutoTranslator.Plugin.Core.Endpoints.Http;
using XUnity.AutoTranslator.Plugin.Core.Web;

namespace GlossaTranslate
{
   internal class GlossaTranslateEndpoint : HttpEndpoint
   {
      private string _url;
      private string _host;
      private int _port;
      private int _batch = 40;
      private int _concurrency = 1;

      public override string Id => "GlossaTranslate";

      public override string FriendlyName => "Glossa";

      public override int MaxConcurrency => _concurrency;

      public override int MaxTranslationsPerRequest => _batch;

      public override void Initialize( IInitializationContext context )
      {
         _url = context.GetOrCreateSetting( "Glossa", "Url", "http://127.0.0.1:5005/toplu" );
         _batch = Clamp( context.GetOrCreateSetting( "Glossa", "MaxTranslationsPerRequest", 40 ), 1, 200 );
         // Tek istek: yapay zekâ çevirirken yeni metinler kuyrukta birikir, sonraki pakete birlikte biner
         _concurrency = Clamp( context.GetOrCreateSetting( "Glossa", "MaxConcurrency", 1 ), 1, 8 );
         var delay = context.GetOrCreateSetting( "Glossa", "BatchDelay", 0.25f );   // kuyruk dolsun diye kısa bekleme

         if( string.IsNullOrEmpty( _url ) ) throw new EndpointInitializationException( "Glossa: Url ayarı boş." );
         var uri = new Uri( _url );
         _host = uri.Host;
         _port = uri.Port;
         context.DisableCertificateChecksFor( _host );
         context.SetTranslationDelay( Math.Max( 0.1f, Math.Min( 2f, delay ) ) );
         context.DisableSpamChecks();
         RaiseBatchBudget();
      }

      // XUnity toplu istekleri ilk 50'den sonra 30 saniyede bire düşürür. Yerel sunucuya istek atarken
      // buna gerek yok; ayar iç (internal) olduğu için yansıma ile yükseltilir. Olmazsa sessizce geçer.
      private static void RaiseBatchBudget()
      {
         try
         {
            var t = typeof( HttpEndpoint ).Assembly.GetType( "XUnity.AutoTranslator.Plugin.Core.Configuration.Settings" );
            var f = t?.GetField( "MaxAvailableBatchOperations", BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic );
            if( f != null && f.FieldType == typeof( int ) && (int)f.GetValue( null ) < 1000000 ) f.SetValue( null, 1000000 );
         }
         catch
         {
         }
      }

      // Glossa kapalıysa hata verme (XUnity birkaç hatadan sonra çeviriyi oyun kapanana kadar kapatır);
      // metinler kuyrukta beklesin, Glossa açılınca kaldığı yerden devam edilsin.
      public override IEnumerator OnBeforeTranslate( IHttpTranslationContext context )
      {
         if( Reachable() ) return null;
         return WaitForServer();
      }

      private IEnumerator WaitForServer()
      {
         var last = DateTime.UtcNow;
         while( true )
         {
            if( ( DateTime.UtcNow - last ).TotalSeconds >= 2 )
            {
               last = DateTime.UtcNow;
               if( Reachable() ) yield break;
            }
            yield return null;
         }
      }

      private bool Reachable()
      {
         try
         {
            using( var c = new TcpClient() )
            {
               var ar = c.BeginConnect( _host, _port, null, null );
               var ok = ar.AsyncWaitHandle.WaitOne( 150 ) && c.Connected;
               if( ok ) c.EndConnect( ar );
               return ok;
            }
         }
         catch
         {
            return false;
         }
      }

      public override void OnCreateRequest( IHttpRequestCreationContext context )
      {
         var texts = context.UntranslatedTexts;
         var body = new StringBuilder();
         body.Append( "from=" ).Append( context.SourceLanguage ).Append( '\n' );
         body.Append( "to=" ).Append( context.DestinationLanguage ).Append( '\n' );
         for( int i = 0; i < texts.Length; i++ )
         {
            body.Append( Convert.ToBase64String( Encoding.UTF8.GetBytes( texts[ i ] ?? "" ) ) ).Append( '\n' );
         }
         var request = new XUnityWebRequest( "POST", _url, body.ToString() );
         request.Headers[ "Content-Type" ] = "text/plain; charset=utf-8";
         context.Complete( request );
      }

      public override void OnExtractTranslation( IHttpTranslationExtractionContext context )
      {
         var expected = context.UntranslatedTexts.Length;
         var lines = ( context.Response.Data ?? "" ).Replace( "\r", "" ).Split( '\n' );
         var result = new string[ expected ];
         int n = 0;
         for( int i = 0; i < lines.Length && n < expected; i++ )
         {
            if( lines[ i ].Length == 0 && i == lines.Length - 1 ) break;   // son boş satır
            result[ n++ ] = Encoding.UTF8.GetString( Convert.FromBase64String( lines[ i ] ) );
         }
         if( n != expected )
         {
            context.Fail( "Glossa: " + expected + " çeviri beklenirken " + n + " geldi." );
            return;
         }
         context.Complete( result );
      }

      private static int Clamp( int v, int lo, int hi ) => v < lo ? lo : ( v > hi ? hi : v );
   }
}
