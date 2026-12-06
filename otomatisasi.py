class Buku:

  def _init_(self, isbn, judul, penulis, stok):
    self.isbn = isbn
    self.judul = judul
    self.penulis = penulis
    self.stok = stok

  def _str_(self):
    return f"[{self.isbn}] {self.judul} - {self.penulis} (Stok: {self.stok})"
    # ---------- Anggota ----------
    def tambah_anggota(self, kode, nama, tipe, kelas, telepon):
        self.conn.execute(
            "INSERT INTO anggota (kode, nama, tipe, kelas, telepon) VALUES (?,?,?,?,?)",
            (kode, nama, tipe, kelas, telepon))
        self.conn.commit()

    def hapus_anggota(self, anggota_id):
        self.conn.execute("DELETE FROM anggota WHERE id=?", (anggota_id,))
        self.conn.commit()

    def daftar_anggota(self, kata=""):
        k = f"%{kata}%"
        return self.conn.execute(
            "SELECT * FROM anggota WHERE kode LIKE ? OR nama LIKE ? OR kelas LIKE ? ORDER BY nama",
            (k, k, k)).fetchall()

    # ---------- Sirkulasi ----------
    def pinjam(self, kode_anggota, kode_buku):
        """Proses peminjaman. Mengembalikan pesan hasil, atau raise ValueError."""
        anggota = self.conn.execute(
            "SELECT * FROM anggota WHERE kode=?", (kode_anggota,)).fetchone()
        if not anggota:
            raise ValueError("Kode anggota tidak ditemukan.")
        buku = self.conn.execute(
            "SELECT * FROM buku WHERE kode=?", (kode_buku,)).fetchone()
        if not buku:
            raise ValueError("Kode buku tidak ditemukan.")
        if buku["stok"] <= 0:
            raise ValueError(f"Stok buku '{buku['judul']}' sedang habis.")

        aturan = ATURAN.get(anggota["tipe"], ATURAN["Siswa"])
        aktif = self.conn.execute(
            "SELECT COUNT(*) FROM transaksi WHERE anggota_id=? AND tgl_kembali IS NULL",
            (anggota["id"],)).fetchone()[0]
        if aktif >= aturan["maks_buku"]:
            raise ValueError(
                f"{anggota['nama']} sudah meminjam {aktif} buku (batas {aturan['maks_buku']}).")

        ada_telat = self.conn.execute(
            "SELECT 1 FROM transaksi WHERE anggota_id=? AND tgl_kembali IS NULL AND tgl_jatuh_tempo < ?",
            (anggota["id"], date.today().isoformat())).fetchone()
        if ada_telat:
            raise ValueError(
                f"{anggota['nama']} masih punya buku yang terlambat. Kembalikan dulu sebelum meminjam lagi.")

        sudah = self.conn.execute(
            "SELECT 1 FROM transaksi WHERE anggota_id=? AND buku_id=? AND tgl_kembali IS NULL",
            (anggota["id"], buku["id"])).fetchone()
        if sudah:
            raise ValueError("Anggota ini sedang meminjam buku yang sama.")

        hari_ini = date.today()
        jatuh_tempo = hari_ini + timedelta(days=aturan["lama_hari"])
        with self.conn:  # transaksi atomik
            self.conn.execute(
                "INSERT INTO transaksi (buku_id, anggota_id, tgl_pinjam, tgl_jatuh_tempo) VALUES (?,?,?,?)",
                (buku["id"], anggota["id"], hari_ini.isoformat(), jatuh_tempo.isoformat()))
            self.conn.execute("UPDATE buku SET stok = stok - 1 WHERE id=?", (buku["id"],))
        return (f"'{buku['judul']}' dipinjam oleh {anggota['nama']}.\n"
                f"Jatuh tempo: {jatuh_tempo.strftime('%d-%m-%Y')}")

    def kembalikan(self, transaksi_id):
        """Proses pengembalian dan hitung denda otomatis."""
        t = self.conn.execute(
            "SELECT * FROM transaksi WHERE id=? AND tgl_kembali IS NULL",
            (transaksi_id,)).fetchone()
        if not t:
            raise ValueError("Transaksi tidak ditemukan atau sudah dikembalikan.")
        hari_ini = date.today()
        jatuh_tempo = date.fromisoformat(t["tgl_jatuh_tempo"])
        telat = max(0, (hari_ini - jatuh_tempo).days)
        denda = telat * DENDA_PER_HARI
        with self.conn:
            self.conn.execute(
                "UPDATE transaksi SET tgl_kembali=?, denda=? WHERE id=?",
                (hari_ini.isoformat(), denda, transaksi_id))
            self.conn.execute("UPDATE buku SET stok = stok + 1 WHERE id=?", (t["buku_id"],))
        return telat, denda

    def pinjaman_aktif(self):
        return self.conn.execute("""
            SELECT t.id, a.kode AS kode_anggota, a.nama, a.kelas, b.kode AS kode_buku, b.judul,
                   t.tgl_pinjam, t.tgl_jatuh_tempo
            FROM transaksi t
            JOIN anggota a ON a.id = t.anggota_id
            JOIN buku b ON b.id = t.buku_id
            WHERE t.tgl_kembali IS NULL
            ORDER BY t.tgl_jatuh_tempo""").fetchall()

    def riwayat(self):
        return self.conn.execute("""
            SELECT t.id, a.nama, b.judul, t.tgl_pinjam, t.tgl_jatuh_tempo,
                   t.tgl_kembali, t.denda
            FROM transaksi t
            JOIN anggota a ON a.id = t.anggota_id
            JOIN buku b ON b.id = t.buku_id
            ORDER BY t.id DESC""").fetchall()
# ============================ ANTARMUKA (GUI) ============================
def fmt_tgl(iso):
    return date.fromisoformat(iso).strftime("%d-%m-%Y") if iso else "-"


def buat_tree(parent, kolom, lebar=None):
    """Buat Treeview dengan scrollbar. kolom: list (id, judul, lebar)."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[k[0] for k in kolom], show="headings", height=12)
    for kid, judul, w in kolom:
        tree.heading(kid, text=judul)
        tree.column(kid, width=w, anchor="w")
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return frame, tree


def isi_tree(tree, baris):
    tree.delete(*tree.get_children())
    for iid, nilai, tag in baris:
        tree.insert("", "end", iid=str(iid), values=nilai, tags=(tag,) if tag else ()

class Aplikasi(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Sistem Sirkulasi Perpustakaan - {NAMA_SEKOLAH}")
        self.geometry("960x600")
        self.minsize(820, 480)
        self.db = Perpustakaan()

        ttk.Label(self, text=f"PERPUSTAKAAN {NAMA_SEKOLAH.upper()}",
                  font=("Segoe UI", 14, "bold")).pack(pady=(10, 0))
        ttk.Label(self, text="Sistem Otomatisasi Sirkulasi Buku").pack()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tab_sirkulasi = ttk.Frame(nb)
        self.tab_buku = ttk.Frame(nb)
        self.tab_anggota = ttk.Frame(nb)
        self.tab_riwayat = ttk.Frame(nb)
        nb.add(self.tab_sirkulasi, text="Sirkulasi")
        nb.add(self.tab_buku, text="Data Buku")
        nb.add(self.tab_anggota, text="Data Anggota")
        nb.add(self.tab_riwayat, text="Riwayat")

        self._ui_sirkulasi()
        self._ui_buku()
        self._ui_anggota()
        self._ui_riwayat()
        self.segarkan_semua()

# ---------- Tab Sirkulasi ----------
    def _ui_sirkulasi(self):
        f = self.tab_sirkulasi
        form = ttk.LabelFrame(f, text="Peminjaman Baru")
        form.pack(fill="x", padx=8, pady=8)
        self.s_anggota = tk.StringVar()
        self.s_buku = tk.StringVar()
        ttk.Label(form, text="NIS / NIP").grid(row=0, column=0, padx=6, pady=6)
        e1 = ttk.Entry(form, textvariable=self.s_anggota, width=18)
        e1.grid(row=0, column=1, padx=6)
        ttk.Label(form, text="Kode Buku").grid(row=0, column=2, padx=6)
        e2 = ttk.Entry(form, textvariable=self.s_buku, width=18)
        e2.grid(row=0, column=3, padx=6)
        e2.bind("<Return>", lambda _e: self.aksi_pinjam())
        ttk.Button(form, text="Pinjam", command=self.aksi_pinjam).grid(row=0, column=4, padx=6)

        ttk.Label(f, text="Buku yang sedang dipinjam (merah = terlambat)").pack(anchor="w", padx=10)
        frame, self.tree_aktif = buat_tree(f, [
            ("anggota", "Anggota", 170), ("buku", "Buku", 260),
            ("pinjam", "Tgl Pinjam", 100), ("tempo", "Jatuh Tempo", 100),
            ("status", "Status", 160)])
        frame.pack(fill="both", expand=True, padx=8, pady=4)
        self.tree_aktif.tag_configure("telat", foreground="#c62828")
        ttk.Button(f, text="Kembalikan Buku Terpilih",
                   command=self.aksi_kembali).pack(pady=8)

    def aksi_pinjam(self):
        try:
            pesan = self.db.pinjam(self.s_anggota.get().strip(), self.s_buku.get().strip())
        except ValueError as e:
            messagebox.showwarning("Peminjaman gagal", str(e))
            return
        messagebox.showinfo("Berhasil", pesan)
        self.s_buku.set("")
        self.segarkan_semua()

    def aksi_kembali(self):
        sel = self.tree_aktif.selection()
        if not sel:
            messagebox.showinfo("Info", "Pilih transaksi yang akan dikembalikan.")
            return
        try:
            telat, denda = self.db.kembalikan(int(sel[0]))
        except ValueError as e:
            messagebox.showwarning("Gagal", str(e))
            return
        if telat:
            messagebox.showwarning(
                "Terlambat",
                f"Terlambat {telat} hari.\nDenda: Rp {denda:,}".replace(",", "."))
        else:
            messagebox.showinfo("Berhasil", "Buku dikembalikan tepat waktu.")
        self.segarkan_semua()

# ---------- Tab Buku ----------
    def _ui_buku(self):
        f = self.tab_buku
        form = ttk.LabelFrame(f, text="Tambah Buku")
        form.pack(fill="x", padx=8, pady=8)
        self.b_kode, self.b_judul = tk.StringVar(), tk.StringVar()
        self.b_penulis, self.b_stok = tk.StringVar(), tk.StringVar(value="1")
        for i, (lbl, var, w) in enumerate([("Kode", self.b_kode, 10), ("Judul", self.b_judul, 28),
                                           ("Penulis", self.b_penulis, 18), ("Stok", self.b_stok, 5)]):
            ttk.Label(form, text=lbl).grid(row=0, column=i * 2, padx=4, pady=6)
            ttk.Entry(form, textvariable=var, width=w).grid(row=0, column=i * 2 + 1, padx=4)
        ttk.Button(form, text="Tambah", command=self.aksi_tambah_buku).grid(row=0, column=8, padx=6)

        cari = ttk.Frame(f)
        cari.pack(fill="x", padx=8)
        self.b_cari = tk.StringVar()
        ttk.Label(cari, text="Cari").pack(side="left")
        e = ttk.Entry(cari, textvariable=self.b_cari, width=30)
        e.pack(side="left", padx=6)
        e.bind("<KeyRelease>", lambda _e: self.segarkan_buku())
        ttk.Button(cari, text="Hapus Terpilih", command=self.aksi_hapus_buku).pack(side="right")

        frame, self.tree_buku = buat_tree(f, [
            ("kode", "Kode", 90), ("judul", "Judul", 340),
            ("penulis", "Penulis", 200), ("stok", "Stok", 70)])
        frame.pack(fill="both", expand=True, padx=8, pady=8)

    def aksi_tambah_buku(self):
        kode, judul = self.b_kode.get().strip(), self.b_judul.get().strip()
        try:
            stok = int(self.b_stok.get())
            if not kode or not judul or stok < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Input salah", "Kode, judul wajib diisi dan stok harus angka >= 0.")
            return
        try:
            self.db.tambah_buku(kode, judul, self.b_penulis.get().strip(), stok)
        except sqlite3.IntegrityError:
            messagebox.showwarning("Duplikat", "Kode buku sudah dipakai.")
            return
        for v in (self.b_kode, self.b_judul, self.b_penulis):
            v.set("")
        self.b_stok.set("1")
        self.segarkan_buku()

    def aksi_hapus_buku(self):
        sel = self.tree_buku.selection()
        if sel and messagebox.askyesno("Konfirmasi", "Hapus buku terpilih?"):
            try:
                self.db.hapus_buku(int(sel[0]))
            except sqlite3.IntegrityError:
                messagebox.showwarning("Gagal", "Buku ini memiliki riwayat transaksi, tidak bisa dihapus.")
            self.segarkan_buku()

 # ---------- Tab Anggota ----------
    def _ui_anggota(self):
        f = self.tab_anggota
        form = ttk.LabelFrame(f, text="Tambah Anggota")
        form.pack(fill="x", padx=8, pady=8)
        self.a_kode, self.a_nama, self.a_telp = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.a_tipe, self.a_kelas = tk.StringVar(value=TIPE_ANGGOTA[0]), tk.StringVar()
        ttk.Label(form, text="NIS / NIP").grid(row=0, column=0, padx=4, pady=6)
        ttk.Entry(form, textvariable=self.a_kode, width=14).grid(row=0, column=1, padx=4)
        ttk.Label(form, text="Nama").grid(row=0, column=2, padx=4)
        ttk.Entry(form, textvariable=self.a_nama, width=26).grid(row=0, column=3, padx=4)
        ttk.Label(form, text="Tipe").grid(row=0, column=4, padx=4)
        ttk.Combobox(form, textvariable=self.a_tipe, values=TIPE_ANGGOTA, width=13,
                     state="readonly").grid(row=0, column=5, padx=4)
        ttk.Label(form, text="Kelas").grid(row=1, column=0, padx=4, pady=6)
        ttk.Entry(form, textvariable=self.a_kelas, width=14).grid(row=1, column=1, padx=4)
        ttk.Label(form, text="Telepon").grid(row=1, column=2, padx=4)
        ttk.Entry(form, textvariable=self.a_telp, width=26).grid(row=1, column=3, padx=4)
        ttk.Button(form, text="Tambah", command=self.aksi_tambah_anggota).grid(row=1, column=5, padx=6)

        cari = ttk.Frame(f)
        cari.pack(fill="x", padx=8)
        self.a_cari = tk.StringVar()
        ttk.Label(cari, text="Cari").pack(side="left")
        e = ttk.Entry(cari, textvariable=self.a_cari, width=30)
        e.pack(side="left", padx=6)
        e.bind("<KeyRelease>", lambda _e: self.segarkan_anggota())
        ttk.Button(cari, text="Hapus Terpilih", command=self.aksi_hapus_anggota).pack(side="right")

        frame, self.tree_anggota = buat_tree(f, [
            ("kode", "NIS / NIP", 110), ("nama", "Nama", 280), ("tipe", "Tipe", 110),
            ("kelas", "Kelas", 110), ("telp", "Telepon", 150)])
        frame.pack(fill="both", expand=True, padx=8, pady=8)

    def aksi_tambah_anggota(self):
        kode, nama = self.a_kode.get().strip(), self.a_nama.get().strip()
        if not kode or not nama:
            messagebox.showwarning("Input salah", "NIS/NIP dan nama wajib diisi.")
            return
        try:
            self.db.tambah_anggota(kode, nama, self.a_tipe.get(),
                                   self.a_kelas.get().strip(), self.a_telp.get().strip())
        except sqlite3.IntegrityError:
            messagebox.showwarning("Duplikat", "NIS/NIP sudah terdaftar.")
            return
        for v in (self.a_kode, self.a_nama, self.a_telp, self.a_kelas):
            v.set("")
        self.segarkan_anggota()

    def aksi_hapus_anggota(self):
        sel = self.tree_anggota.selection()
        if sel and messagebox.askyesno("Konfirmasi", "Hapus anggota terpilih?"):
            try:
                self.db.hapus_anggota(int(sel[0]))
            except sqlite3.IntegrityError:
                messagebox.showwarning("Gagal", "Anggota ini memiliki riwayat transaksi, tidak bisa dihapus.")
            self.segarkan_anggota()

# ---------- Tab Riwayat ----------
    def _ui_riwayat(self):
        frame, self.tree_riwayat = buat_tree(self.tab_riwayat, [
            ("anggota", "Anggota", 150), ("buku", "Buku", 230), ("pinjam", "Pinjam", 90),
            ("tempo", "Jatuh Tempo", 90), ("kembali", "Kembali", 90), ("denda", "Denda (Rp)", 90)])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        self.tree_riwayat.tag_configure("denda", foreground="#c62828")

    # ---------- Penyegaran data ----------
    def segarkan_buku(self):
        isi_tree(self.tree_buku, [
            (r["id"], (r["kode"], r["judul"], r["penulis"], r["stok"]), None)
            for r in self.db.daftar_buku(self.b_cari.get().strip())])

    def segarkan_anggota(self):
        isi_tree(self.tree_anggota, [
            (r["id"], (r["kode"], r["nama"], r["tipe"], r["kelas"], r["telepon"]), None)
            for r in self.db.daftar_anggota(self.a_cari.get().strip())])

    def segarkan_sirkulasi(self):
        baris = []
        hari_ini = date.today()
        for r in self.db.pinjaman_aktif():
            tempo = date.fromisoformat(r["tgl_jatuh_tempo"])
            telat = (hari_ini - tempo).days
            if telat > 0:
                status, tag = f"Terlambat {telat} hari (Rp {telat * DENDA_PER_HARI:,})".replace(",", "."), "telat"
            else:
                status, tag = f"Sisa {-telat} hari", None
            baris.append((r["id"], (f"{r['nama']} ({r['kelas'] or 'Guru/Karyawan'})", f"{r['kode_buku']} - {r['judul']}",
                                    fmt_tgl(r["tgl_pinjam"]), fmt_tgl(r["tgl_jatuh_tempo"]), status), tag))
        isi_tree(self.tree_aktif, baris)

    def segarkan_riwayat(self):
        isi_tree(self.tree_riwayat, [
            (r["id"], (r["nama"], r["judul"], fmt_tgl(r["tgl_pinjam"]), fmt_tgl(r["tgl_jatuh_tempo"]),
                       fmt_tgl(r["tgl_kembali"]), r["denda"]), "denda" if r["denda"] else None)
            for r in self.db.riwayat()])

    def segarkan_semua(self):
        self.segarkan_sirkulasi()
        self.segarkan_buku()
        self.segarkan_anggota()
        self.segarkan_riwayat()


if __name__ == "__main__":
    Aplikasi().mainloop()
