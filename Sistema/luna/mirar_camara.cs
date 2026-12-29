using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Threading;
using Windows.Devices.Enumeration; using Windows.Foundation; using Windows.Media.Capture; using Windows.Media.MediaProperties; using Windows.Storage.Streams;
// Toma dos fotos con cada cámara, SOLO en memoria: imprime brillo, detalle y cuánto cambian. No guarda ni muestra imágenes.
public static class MirarCamara {
  static void Espera(IAsyncInfo o) {
    for (int i = 0; i < 400 && o.Status == AsyncStatus.Started; i++) Thread.Sleep(50);
    if (o.Status == AsyncStatus.Started) throw new TimeoutException();
    if (o.Status == AsyncStatus.Error) throw o.ErrorCode; }
  static double[] Foto(MediaCapture c) {
    using (var s = new InMemoryRandomAccessStream()) {
      var f = c.CapturePhotoToStreamAsync(ImageEncodingProperties.CreateJpeg(), s); Espera(f); f.GetResults();
      var datos = new byte[(int)s.Size]; var lector = new DataReader(s.GetInputStreamAt(0));
      var l = lector.LoadAsync((uint)datos.Length); Espera(l); l.GetResults(); lector.ReadBytes(datos);
      using (var b = new Bitmap(new MemoryStream(datos))) { var v = new double[1024];
        for (int i = 0; i < 1024; i++) { var p = b.GetPixel((i % 32) * b.Width / 32, (i / 32) * b.Height / 32); v[i] = (p.R + p.G + p.B) / 3.0; } return v; } } }
  static string N(double x) { return x.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture); }
  static string Una(DeviceInformation d) {
    string error = ""; double brillo = 0, detalle = 0, cambio = 0;
    try { using (var c = new MediaCapture()) {
      var ini = c.InitializeAsync(new MediaCaptureInitializationSettings { VideoDeviceId = d.Id, StreamingCaptureMode = StreamingCaptureMode.Video }); Espera(ini); ini.GetResults();
      Foto(c); Thread.Sleep(1500); var a = Foto(c); Thread.Sleep(300); var b = Foto(c);
      foreach (var x in b) brillo += x / b.Length;
      for (int i = 0; i < b.Length; i++) { detalle += Math.Abs(b[i] - brillo) / b.Length; cambio += Math.Abs(a[i] - b[i]) / b.Length; } } }
    catch (Exception e) { error = e.GetType().Name + " 0x" + e.HResult.ToString("X8"); }
    return "{\"nombre\":\"" + d.Name.Replace("\\", "").Replace("\"", "") + "\",\"brillo\":" + N(brillo) + ",\"detalle\":" + N(detalle) + ",\"cambio\":" + N(cambio) + ",\"error\":\"" + error + "\"}"; }
  public static int Main() { Console.OutputEncoding = new System.Text.UTF8Encoding(false); var r = new List<string>();
    var o = DeviceInformation.FindAllAsync(DeviceClass.VideoCapture); Espera(o);
    foreach (var d in o.GetResults()) r.Add(Una(d));
    Console.WriteLine("[" + string.Join(",", r) + "]"); return 0; }
}