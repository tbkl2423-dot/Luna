using System; using System.IO; using System.Runtime.InteropServices; using Microsoft.Win32.SafeHandles;
// Cuenta el espacio libre en el mapa del propio disco (NTFS o exFAT), sin preguntarle a Windows cuánto queda. Solo lee.
public static class Espacio {
  [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern SafeFileHandle CreateFile(string n, uint a, uint s, IntPtr p, uint c, uint f, IntPtr t);
  static byte[] Leer(FileStream d, long pos, int largo) {
    long ini = pos / 4096 * 4096; int total = (int)((pos - ini + largo + 4095) / 4096 * 4096); var b = new byte[total]; d.Position = ini;
    for (int n = 0; n < total;) { int x = d.Read(b, n, total - n); if (x <= 0) throw new EndOfStreamException(); n += x; }
    var r = new byte[largo]; Array.Copy(b, pos - ini, r, 0, largo); return r; }
  static long quedan, libres;
  static void Contar(byte[] b) { foreach (byte x in b) for (int i = 0; i < 8 && quedan > 0; i++, quedan--) if ((x >> i & 1) == 0) libres++; }
  static void Tramo(FileStream d, long pos, long largo) {
    while (largo > 0 && quedan > 0) { int n = (int)Math.Min(largo, 1 << 20); Contar(Leer(d, pos, n)); pos += n; largo -= n; } }
  public static long Libre(string letra) {
    var h = CreateFile(@"\\.\" + letra + ":", 0x80000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
    if (h.IsInvalid) throw new IOException("no abre " + letra);
    using (var d = new FileStream(h, FileAccess.Read, 4096)) { var a = Leer(d, 0, 512); string tipo = System.Text.Encoding.ASCII.GetString(a, 3, 8).Trim(); libres = 0;
      if (tipo == "NTFS") {
        int sector = BitConverter.ToUInt16(a, 11), spc = a[13] > 128 ? 1 << (256 - a[13]) : a[13]; long cl = (long)sector * spc;
        int rec = (sbyte)a[64] < 0 ? 1 << -(sbyte)a[64] : (int)(a[64] * cl); quedan = BitConverter.ToInt64(a, 40) / spc;
        var m = Leer(d, BitConverter.ToInt64(a, 48) * cl + 6L * rec, rec);
        if (m[0] != 'F' || m[1] != 'I') throw new InvalidDataException("registro del mapa");
        int us = BitConverter.ToUInt16(m, 4); for (int i = 1; i < BitConverter.ToUInt16(m, 6); i++) { m[i * 512 - 2] = m[us + i * 2]; m[i * 512 - 1] = m[us + i * 2 + 1]; }
        for (int p = BitConverter.ToUInt16(m, 20); p + 16 < rec && BitConverter.ToUInt32(m, p) != 0xFFFFFFFF; p += (int)BitConverter.ToUInt32(m, p + 4)) {
          if (BitConverter.ToUInt32(m, p) != 0x80 || m[p + 8] != 1 || m[p + 9] != 0) continue;
          long lcn = 0, falta = BitConverter.ToInt64(m, p + 48); int q = p + BitConverter.ToUInt16(m, p + 32);
          while (m[q] != 0) { int nl = m[q] & 15, no = m[q] >> 4; long l = 0, o = 0; q++;
            for (int i = 0; i < nl; i++) l |= (long)m[q + i] << 8 * i; q += nl;
            for (int i = 0; i < no; i++) o |= (long)m[q + i] << 8 * i; if (no > 0 && no < 8 && (m[q + no - 1] & 128) != 0) o -= 1L << 8 * no; q += no;
            lcn += o; long n = Math.Min(l * cl, falta); Tramo(d, lcn * cl, n); falta -= n; }
          if (quedan > 0) throw new InvalidDataException("mapa incompleto"); return libres * cl; }
        throw new InvalidDataException("sin mapa"); }
      if (tipo == "EXFAT") {
        long sector = 1L << a[108], cl = sector << a[109], datos = BitConverter.ToUInt32(a, 88) * sector; quedan = BitConverter.ToUInt32(a, 92);
        var raiz = Leer(d, datos + (BitConverter.ToUInt32(a, 96) - 2L) * cl, (int)Math.Min(cl, 1 << 20));
        for (int p = 0; p < raiz.Length; p += 32) if (raiz[p] == 0x81) {
          Tramo(d, datos + (BitConverter.ToUInt32(raiz, p + 20) - 2L) * cl, BitConverter.ToInt64(raiz, p + 24));
          if (quedan > 0) throw new InvalidDataException("mapa incompleto"); return libres * cl; }
        throw new InvalidDataException("sin mapa"); }
      throw new NotSupportedException(tipo); } }
}