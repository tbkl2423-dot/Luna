using System; using System.Collections.Generic; using System.Threading; using Windows.Devices.Bluetooth.Advertisement;
// Cuenta las señales Bluetooth que de verdad llegan a la antena. Solo escucha; no imprime direcciones ni nombres.
public static class OirBluetooth {
  public static int Main(string[] a) {
    int ms = a.Length > 0 ? int.Parse(a[0]) : 8000, n = 0, mejor = -999; var quien = new HashSet<ulong>(); string error = "";
    try {
      var w = new BluetoothLEAdvertisementWatcher(); w.ScanningMode = BluetoothLEScanningMode.Active;
      w.Received += (s, e) => { lock (quien) { n++; quien.Add(e.BluetoothAddress); if (e.RawSignalStrengthInDBm > mejor) mejor = e.RawSignalStrengthInDBm; } };
      w.Stopped += (s, e) => { if (e.Error.ToString() != "Success") error = e.Error.ToString(); };
      w.Start(); Thread.Sleep(ms); if (w.Status.ToString() == "Aborted" && error == "") error = "Aborted"; w.Stop(); Thread.Sleep(300);
    } catch (Exception e) { error = e.GetType().Name; }
    lock (quien) Console.WriteLine("{\"senales\":" + n + ",\"aparatos\":" + quien.Count + ",\"mejor_dbm\":" + mejor + ",\"error\":\"" + error + "\"}");
    return 0;
  } }