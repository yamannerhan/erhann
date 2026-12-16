// EROAI Yonetici paneli (v2): GitHub'a DOGRUDAN (REST API) baglanir; git, gh, depo klasoru GEREKMEZ.
// Tek seferlik: GitHub'da token olustur -> panele yapistir. Sonra anahtar uret/iptal/sil ve surum yayinla.
package main

import (
	"archive/zip"
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	_ "embed"
	"encoding/base32"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

//go:embed index.html
var page []byte

//go:embed update.zip
var embZip []byte

//go:embed build.txt
var embBuild string

//go:embed gizli.hex
var embeddedKey []byte

const ownerKeyID = "49ea356270ad"

type Config struct {
	Repo  string `json:"repo"`
	Eroai string `json:"eroai"`
}

// Anahtar kayitlari BILEREK genel map[string]any olarak tutulur (dar bir struct DEGIL): gercek
// licenses.json dosyasinda, bu panelin ilk yazildigi andan sonra elle/baska bir yoldan eklenmis
// alanlar var (device, owner, type, chip, unit, amount, "1saat"/"1gun" gibi plan degerleri...).
// Dar bir struct'tan okuyup yazmak bu alanlari HER mutasyonda (anahtar ekle/iptal/sil) SESSIZCE
// SILERDI -- gercek, kullanimda olan musteri anahtarlarinda veri kaybina yol acardi. Bu yuzden
// okunan HER alan, taninmasa bile, oldugu gibi geri yazilir.
type Key = map[string]any

// Mode: "kullanim serbest modu" -- acikken HICBIR kullanicidan lisans anahtari istenmez (herkes
// serbestce kullanir); kapatilinca HERKESTEN tekrar anahtar istenir VE lisanssiz kullaniciya
// EROAI'nin kendi (sahibinin) WhatsApp numarasina yonlendiren bir buton gosterilir (anahtar
// almasi icin iletisime gecsin diye). licenses.json'un AYNI dosyasinda "mode" alani olarak
// tutulur (ayri bir indirme/istek gerekmesin diye); readRegistry/writeRegistry bu alani KEYS ile
// BIRLIKTE tasir, yoksa bir anahtar islemi (ekle/iptal/sil) bu alani sessizce SILERDI.
type Mode struct {
	Serbest  bool   `json:"serbest"`
	WhatsApp string `json:"whatsapp"`
}

var (
	cfgDir   string
	cfg      Config
	token    string // panel oturum anahtari
	ghTok    string // GitHub token (bellekte; diskte DPAPI ile sifreli)
	login    string
	lastPing atomic.Int64
	plans    = map[string]byte{"gunluk": 1, "haftalik": 2, "yillik": 3, "sinirsiz": 4}
)

// ---------- Windows DPAPI (token diskte duz yazilmaz) ----------
type dataBlob struct {
	cbData uint32
	pbData *byte
}

func dpapi(in []byte, protect bool) ([]byte, error) {
	crypt := syscall.NewLazyDLL("crypt32.dll")
	k32 := syscall.NewLazyDLL("kernel32.dll")
	fn := crypt.NewProc("CryptUnprotectData")
	if protect {
		fn = crypt.NewProc("CryptProtectData")
	}
	var out dataBlob
	i := dataBlob{uint32(len(in)), &in[0]}
	r, _, err := fn.Call(uintptr(unsafe.Pointer(&i)), 0, 0, 0, 0, 0, uintptr(unsafe.Pointer(&out)))
	if r == 0 {
		return nil, err
	}
	defer k32.NewProc("LocalFree").Call(uintptr(unsafe.Pointer(out.pbData)))
	return append([]byte(nil), unsafe.Slice(out.pbData, out.cbData)...), nil
}

func saveToken(t string) {
	b, err := dpapi([]byte(t), true)
	if err != nil {
		return
	}
	os.WriteFile(filepath.Join(cfgDir, "token.bin"), b, 0o600)
}

func loadToken() {
	b, err := os.ReadFile(filepath.Join(cfgDir, "token.bin"))
	if err != nil {
		return
	}
	if p, err := dpapi(b, false); err == nil {
		ghTok = string(p)
	}
}

// ---------- ayar ----------
func loadCfg() {
	cfgDir = filepath.Join(os.Getenv("APPDATA"), "EROAI_Yonetici")
	if os.Getenv("APPDATA") == "" {
		h, _ := os.UserHomeDir()
		cfgDir = filepath.Join(h, ".eroai_yonetici")
	}
	os.MkdirAll(cfgDir, 0o700)
	kp := filepath.Join(cfgDir, "lisans_gizli.key")
	if _, err := os.Stat(kp); err != nil {
		os.WriteFile(kp, embeddedKey, 0o600)
	}
	cfg = Config{Repo: "yamannerhan/erhann", Eroai: filepath.Join(os.Getenv("LOCALAPPDATA"), "Programs", "EROAI")}
	if b, err := os.ReadFile(filepath.Join(cfgDir, "ayar.json")); err == nil {
		json.Unmarshal(b, &cfg)
	}
	loadToken()
}

func saveCfg() {
	b, _ := json.MarshalIndent(cfg, "", "  ")
	os.WriteFile(filepath.Join(cfgDir, "ayar.json"), b, 0o600)
}

// ---------- GitHub REST ----------
func ghDo(method, path string, body any) (int, []byte, error) {
	var rd io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rd = bytes.NewReader(b)
	}
	u := path
	if !strings.HasPrefix(path, "http") {
		u = "https://api.github.com" + path
	}
	req, _ := http.NewRequest(method, u, rd)
	req.Header.Set("Authorization", "Bearer "+ghTok)
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	req.Header.Set("User-Agent", "EROAI-Yonetici")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := (&http.Client{Timeout: 60 * time.Second}).Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	b, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, b, nil
}

func ghMsg(b []byte) string {
	var m struct {
		Message string `json:"message"`
	}
	json.Unmarshal(b, &m)
	if m.Message == "" {
		return string(b)
	}
	return m.Message
}

func verifyToken(t string) (string, error) {
	old := ghTok
	ghTok = t
	code, b, err := ghDo("GET", "/user", nil)
	if err != nil {
		ghTok = old
		return "", fmt.Errorf("GitHub'a ulaşılamadı: %v", err)
	}
	if code != 200 {
		ghTok = old
		return "", fmt.Errorf("Token kabul edilmedi (%d): %s", code, ghMsg(b))
	}
	var u struct {
		Login string `json:"login"`
	}
	json.Unmarshal(b, &u)
	return u.Login, nil
}

func ensureRepo() error {
	code, _, err := ghDo("GET", "/repos/"+cfg.Repo, nil)
	if err != nil {
		return err
	}
	if code == 200 {
		return nil
	}
	if code != 404 {
		return fmt.Errorf("depo denetlenemedi (%d)", code)
	}
	name := cfg.Repo[strings.Index(cfg.Repo, "/")+1:]
	code, b, _ := ghDo("POST", "/user/repos", map[string]any{"name": name, "private": false, "auto_init": true, "description": "EROAI güncelleme ve lisans kayıtları"})
	if code != 201 {
		return fmt.Errorf("depo oluşturulamadı: %s", ghMsg(b))
	}
	time.Sleep(2 * time.Second)
	return nil
}

// licenses.json'u GitHub'dan okur -> (anahtarlar, mode, sha). "mode" alani yoksa (eski/ilk
// kayit defteri) sifir deger doner: Serbest=false (guvenli varsayilan -- herkesten anahtar
// istenir, panelden ACIKCA "serbest mod" acilmadan KIMSE atlanmaz).
func readRegistry() ([]Key, Mode, string, error) {
	code, b, err := ghDo("GET", "/repos/"+cfg.Repo+"/contents/licenses.json", nil)
	if err != nil {
		return nil, Mode{}, "", err
	}
	if code == 404 {
		return nil, Mode{}, "", nil
	}
	if code != 200 {
		return nil, Mode{}, "", fmt.Errorf("kayıt defteri okunamadı: %s", ghMsg(b))
	}
	var c struct {
		Content string `json:"content"`
		SHA     string `json:"sha"`
	}
	json.Unmarshal(b, &c)
	raw, _ := base64.StdEncoding.DecodeString(strings.ReplaceAll(c.Content, "\n", ""))
	var d struct {
		Keys []Key `json:"keys"`
		Mode Mode  `json:"mode"`
	}
	json.Unmarshal(raw, &d)
	return d.Keys, d.Mode, c.SHA, nil
}

func writeRegistry(keys []Key, mode Mode, sha string, msg string) error {
	if keys == nil {
		keys = []Key{}
	}
	raw, _ := json.MarshalIndent(map[string]any{"keys": keys, "mode": mode}, "", "  ")
	body := map[string]any{"message": msg, "content": base64.StdEncoding.EncodeToString(raw)}
	if sha != "" {
		body["sha"] = sha
	}
	code, b, err := ghDo("PUT", "/repos/"+cfg.Repo+"/contents/licenses.json", body)
	if err != nil {
		return err
	}
	if code != 200 && code != 201 {
		return fmt.Errorf("GitHub'a yazılamadı (%d): %s", code, ghMsg(b))
	}
	return nil
}

// mutateRegistry: sadece ANAHTAR listesini degistirir, "mode" alanini OLDUGU GIBI korur
// (okur, f'yi SADECE keys'e uygular, mode'u degismeden geri yazar).
func mutateRegistry(msg string, f func([]Key) []Key) error {
	keys, mode, sha, err := readRegistry()
	if err != nil {
		return err
	}
	return writeRegistry(f(keys), mode, sha, msg)
}

// mutateMode: sadece "serbest mod"/WhatsApp ayarini degistirir, ANAHTAR listesini OLDUGU GIBI korur.
func mutateMode(msg string, f func(Mode) Mode) error {
	keys, mode, sha, err := readRegistry()
	if err != nil {
		return err
	}
	return writeRegistry(keys, f(mode), sha, msg)
}

func setupAll() (string, error) {
	if err := ensureRepo(); err != nil {
		return "", err
	}
	err := mutateRegistry("licenses.json hazırlandı", func(ks []Key) []Key {
		for _, k := range ks {
			if k["id"] == ownerKeyID {
				return ks
			}
		}
		return append(ks, Key{"id": ownerKeyID, "plan": "sinirsiz", "note": "ERHAN (sahip)", "status": "active", "created": time.Now().Format("2006-01-02")})
	})
	if err != nil {
		return "", err
	}
	msg := "GitHub bağlandı: " + login + " · depo " + cfg.Repo + " hazır."
	if setEroaiRepo() {
		msg += " EROAI'ya depo adı yazıldı."
	}
	return msg, nil
}

func setEroaiRepo() bool {
	p := filepath.Join(cfg.Eroai, "sistem", "config", "eroai_settings.json")
	m := map[string]any{}
	if b, err := os.ReadFile(p); err == nil {
		json.Unmarshal(b, &m)
	}
	m["update_repo"] = cfg.Repo
	os.MkdirAll(filepath.Dir(p), 0o755)
	b, _ := json.MarshalIndent(m, "", "  ")
	return os.WriteFile(p, b, 0o644) == nil
}

// ---------- anahtar ----------
func privKey() (ed25519.PrivateKey, error) {
	b, err := os.ReadFile(filepath.Join(cfgDir, "lisans_gizli.key"))
	if err != nil {
		return nil, err
	}
	seed, err := hex.DecodeString(strings.TrimSpace(string(b)))
	if err != nil || len(seed) != 32 {
		return nil, fmt.Errorf("gizli anahtar dosyası bozuk")
	}
	return ed25519.NewKeyFromSeed(seed), nil
}

func makeKey(plan string) (string, string, error) {
	pk, err := privKey()
	if err != nil {
		return "", "", err
	}
	code, ok := plans[plan]
	if !ok {
		return "", "", fmt.Errorf("geçersiz plan")
	}
	id := make([]byte, 6)
	rand.Read(id)
	var by uint32
	if plan != "sinirsiz" {
		by = uint32(time.Now().Add(365 * 24 * time.Hour).Unix())
	}
	payload := append([]byte{1, code}, id...)
	b := make([]byte, 4)
	binary.BigEndian.PutUint32(b, by)
	payload = append(payload, b...)
	raw := append(payload, ed25519.Sign(pk, payload)...)
	s := strings.TrimRight(base32.StdEncoding.EncodeToString(raw), "=")
	var parts []string
	for i := 0; i < len(s); i += 5 {
		e := i + 5
		if e > len(s) {
			e = len(s)
		}
		parts = append(parts, s[i:e])
	}
	return "EROAI-" + strings.Join(parts, "-"), hex.EncodeToString(id), nil
}

// ---------- surum ----------
func buildNo() string {
	b, err := os.ReadFile(filepath.Join(cfg.Eroai, "sistem", "version.py"))
	if err != nil {
		return ""
	}
	m := regexp.MustCompile(`BUILD\s*=\s*"([^"]+)"`).FindSubmatch(b)
	if m == nil {
		return ""
	}
	return string(m[1])
}

var exDirs = map[string]bool{"tests": true, "__pycache__": true, "ui_profile": true, "_yedekler": true, "ui_custom": true, ".pytest_cache": true, ".venv": true, "browser_profile": true, ".git": true, "tts_cache": true, "exe": true, "panel": true}
var exFiles = map[string]bool{"eroai_gizli.json": true, "eroai_profil.json": true, "eroai_zamanli.json": true, "eroai_anahtar.bin": true, "sari_gizli.json": true, "sari_anahtar.bin": true, "sari_profil.json": true, "sari_zamanli.json": true, "erhan_desktop.db": true, "eroai_settings.json": true, "sari_settings.json": true, "test.db": true, "licenses.json": true, "lisans_gizli.key": true, "eroai_log.txt": true, "sari_log.txt": true, "api_keys.json": true}

func buildZip() ([]byte, int, error) {
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	n := 0
	err := filepath.Walk(cfg.Eroai, func(p string, fi os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if fi.IsDir() {
			if exDirs[fi.Name()] && p != cfg.Eroai {
				return filepath.SkipDir
			}
			return nil
		}
		if exFiles[fi.Name()] || strings.HasSuffix(fi.Name(), ".pyc") || strings.HasSuffix(fi.Name(), ".key") || strings.HasSuffix(fi.Name(), ".eroai_part") {
			return nil
		}
		rel, _ := filepath.Rel(cfg.Eroai, p)
		w, err := zw.Create(filepath.ToSlash(rel))
		if err != nil {
			return err
		}
		src, err := os.Open(p)
		if err != nil {
			return nil
		}
		defer src.Close()
		io.Copy(w, src)
		n++
		return nil
	})
	if err != nil {
		return nil, n, err
	}
	zw.Close()
	return buf.Bytes(), n, nil
}

func publishRelease(embedded bool) (string, error) {
	var bn string
	var zb []byte
	var n int
	var err error
	if embedded {
		bn = strings.TrimSpace(embBuild)
		zb = embZip
		n = -1
	} else {
		bn = buildNo()
		if bn == "" {
			return "", fmt.Errorf("EROAI klasörü bulunamadı (sistem\\version.py yok). Ayarlardan klasörü düzelt")
		}
	}
	if err := ensureRepo(); err != nil {
		return "", err
	}
	if !embedded {
		zb, n, err = buildZip()
		if err != nil {
			return "", err
		}
	}
	sum := sha256.Sum256(zb)
	shaTxt := []byte(hex.EncodeToString(sum[:]) + "  EROAI_update.zip\n")
	var rel struct {
		ID        int64  `json:"id"`
		UploadURL string `json:"upload_url"`
		Assets    []struct {
			ID   int64  `json:"id"`
			Name string `json:"name"`
		} `json:"assets"`
	}
	code, b, _ := ghDo("GET", "/repos/"+cfg.Repo+"/releases/tags/"+bn, nil)
	if code == 200 {
		json.Unmarshal(b, &rel)
	} else {
		code, b, _ = ghDo("POST", "/repos/"+cfg.Repo+"/releases", map[string]any{"tag_name": bn, "name": "EROAI " + bn, "body": "EROAI " + bn})
		if code != 201 {
			return "", fmt.Errorf("sürüm oluşturulamadı: %s", ghMsg(b))
		}
		json.Unmarshal(b, &rel)
	}
	for _, a := range rel.Assets {
		if a.Name == "EROAI_update.zip" || a.Name == "EROAI_update.zip.sha256" {
			ghDo("DELETE", fmt.Sprintf("/repos/%s/releases/assets/%d", cfg.Repo, a.ID), nil)
		}
	}
	up := strings.Split(rel.UploadURL, "{")[0]
	for name, data := range map[string][]byte{"EROAI_update.zip": zb, "EROAI_update.zip.sha256": shaTxt} {
		req, _ := http.NewRequest("POST", up+"?name="+url.QueryEscape(name), bytes.NewReader(data))
		req.Header.Set("Authorization", "Bearer "+ghTok)
		req.Header.Set("Content-Type", "application/octet-stream")
		req.Header.Set("Accept", "application/vnd.github+json")
		req.Header.Set("User-Agent", "EROAI-Yonetici")
		resp, err := (&http.Client{Timeout: 10 * time.Minute}).Do(req)
		if err != nil {
			return "", err
		}
		rb, _ := io.ReadAll(resp.Body)
		resp.Body.Close()
		if resp.StatusCode != 201 {
			return "", fmt.Errorf("%s yüklenemedi: %s", name, ghMsg(rb))
		}
	}
	return fmt.Sprintf("Sürüm %s GitHub'a yayınlandı (%d dosya, %.1f MB). EROAI'lar Ayarlar > Güncelle ile alır.", bn, n, float64(len(zb))/1048576), nil
}

// ---------- sunucu ----------
func jsonOut(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(v)
}

func fail(err error) map[string]any { return map[string]any{"ok": false, "msg": err.Error()} }

// normalizeWhatsApp: kullanicinin girdigi her bicimdeki (0536..., +90536..., 90536... vb.)
// numarayi wa.me baglantisinin bekledigi SADECE-RAKAM, ULKE KODLU bicime cevirir (90XXXXXXXXXX).
// Boylece panelden "05369585490" girilse bile dogru wa.me linki uretilir.
func normalizeWhatsApp(raw string) string {
	digits := regexp.MustCompile(`\D`).ReplaceAllString(raw, "")
	if digits == "" {
		return ""
	}
	if strings.HasPrefix(digits, "0") {
		digits = "90" + digits[1:]
	} else if len(digits) == 10 { // "536..." gibi basinda 0/90 olmadan girilmisse
		digits = "90" + digits
	}
	return digits
}

func openDefault(u string) {
	exec.Command("rundll32", "url.dll,FileProtocolHandler", u).Start()
}

// Build -76: kullanici istegiyle (artik telefondan "EROAI Yonetici" APK'siyla yonetiyor) bu masaustu
// paneli TAMAMEN devre disi birakildi. Calisirsa sadece bunu soyler ve hemen cikar -- sessizce hicbir
// sey yapmaz ve KESINLIKLE licenses.json/promos.json gibi dosyalara DOKUNMAZ.
const _devreDisiHTML = `<!doctype html><html lang="tr"><head><meta charset="utf-8">
<title>EROAI Yonetici (PC) - devre disi</title>
<style>body{font-family:system-ui,Segoe UI,sans-serif;background:#07152b;color:#eaf4ff;display:flex;
align-items:center;justify-content:center;min-height:100vh;margin:0}
div{max-width:520px;padding:32px;text-align:center}
h1{color:#6cc0ff;font-size:20px}p{color:#b7cbe6;line-height:1.5}</style></head>
<body><div><h1>Bu masaustu yonetici paneli artik kullanilmiyor</h1>
<p>Lisans/anahtar yonetimi artik <b>telefondaki EROAI Yonetici uygulamasi</b> uzerinden yapiliyor.
Bu program hicbir sey yapmadan kapanir; licenses.json/promos.json dosyalarina dokunmadi.</p></div></body></html>`

func main() {
	openDefault("data:text/html," + _devreDisiHTML)
	return
	// Asagisi artik calismiyor (devre disi) -- gelecekte gerekirse geri acilabilir diye SILINMEDI.
	loadCfg()
	if ghTok != "" {
		if l, err := verifyToken(ghTok); err == nil {
			login = l
		} else {
			ghTok = ""
		}
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		os.Exit(1)
	}
	tb := make([]byte, 12)
	rand.Read(tb)
	token = hex.EncodeToString(tb)
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("t") != token {
			http.Error(w, "403", 403)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(page)
	})
	api := func(h func(r *http.Request) any) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			if r.Header.Get("X-T") != token {
				http.Error(w, "403", 403)
				return
			}
			jsonOut(w, h(r))
		}
	}
	body := func(r *http.Request) map[string]string {
		m := map[string]string{}
		json.NewDecoder(io.LimitReader(r.Body, 1<<16)).Decode(&m)
		return m
	}
	mux.HandleFunc("/api/ping", api(func(r *http.Request) any { lastPing.Store(time.Now().Unix()); return map[string]any{"ok": true} }))
	mux.HandleFunc("/api/state", api(func(r *http.Request) any {
		st := map[string]any{"cfg": cfg, "login": login, "baglandi": ghTok != "" && login != "", "build": buildNo(), "eroaiVar": buildNo() != ""}
		if ghTok != "" && login != "" {
			ks, md, _, err := readRegistry()
			if err != nil {
				st["hata"] = err.Error()
			}
			st["keys"] = ks
			st["serbest"] = md.Serbest
			st["whatsapp"] = md.WhatsApp
		}
		return st
	}))
	mux.HandleFunc("/api/openpage", api(func(r *http.Request) any {
		openDefault("https://github.com/settings/tokens/new?scopes=repo&description=EROAI%20Yonetici&default_expires_at=none")
		return map[string]any{"ok": true, "msg": "GitHub sayfası tarayıcıda açıldı."}
	}))
	mux.HandleFunc("/api/connect", api(func(r *http.Request) any {
		t := strings.TrimSpace(body(r)["token"])
		if len(t) < 20 {
			return fail(fmt.Errorf("Token eksik görünüyor. GitHub'ın verdiği 'ghp_...' kodunun tamamını yapıştır"))
		}
		l, err := verifyToken(t)
		if err != nil {
			return fail(err)
		}
		login = l
		saveToken(t)
		if cfg.Repo == "" || !strings.Contains(cfg.Repo, "/") {
			cfg.Repo = login + "/sari"
		}
		saveCfg()
		msg, err := setupAll()
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "msg": msg}
	}))
	mux.HandleFunc("/api/config", api(func(r *http.Request) any {
		b := body(r)
		cfg.Repo = strings.Trim(strings.TrimPrefix(strings.TrimSpace(b["repo"]), "https://github.com/"), "/")
		if s := strings.TrimSpace(b["eroai"]); s != "" {
			cfg.Eroai = s
		}
		saveCfg()
		msg, err := setupAll()
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "msg": msg}
	}))
	mux.HandleFunc("/api/disconnect", api(func(r *http.Request) any {
		ghTok, login = "", ""
		os.Remove(filepath.Join(cfgDir, "token.bin"))
		return map[string]any{"ok": true, "msg": "GitHub bağlantısı kaldırıldı."}
	}))
	mux.HandleFunc("/api/key", api(func(r *http.Request) any {
		b := body(r)
		k, id, err := makeKey(b["plan"])
		if err != nil {
			return fail(err)
		}
		err = mutateRegistry("anahtar eklendi", func(ks []Key) []Key {
			return append(ks, Key{"id": id, "plan": b["plan"], "note": b["note"], "status": "active", "created": time.Now().Format("2006-01-02")})
		})
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "key": k, "id": id, "msg": "Anahtar üretildi ve GitHub kayıt defterine eklendi."}
	}))
	mux.HandleFunc("/api/keyact", api(func(r *http.Request) any {
		b := body(r)
		err := mutateRegistry("anahtar "+b["act"], func(ks []Key) []Key {
			var out []Key
			for _, k := range ks {
				if k["id"] == b["id"] {
					switch b["act"] {
					case "sil":
						continue
					case "iptal":
						k["status"] = "revoked"
					case "ac":
						k["status"] = "active"
					}
				}
				out = append(out, k)
			}
			return out
		})
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "msg": "Tamam; GitHub'a işlendi."}
	}))
	mux.HandleFunc("/api/mode", api(func(r *http.Request) any {
		_, mode, _, err := readRegistry()
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "serbest": mode.Serbest, "whatsapp": mode.WhatsApp}
	}))
	mux.HandleFunc("/api/mode_set", api(func(r *http.Request) any {
		b := body(r)
		serbest := b["serbest"] == "1" || strings.EqualFold(b["serbest"], "true")
		wa := normalizeWhatsApp(b["whatsapp"])
		if !serbest && wa == "" {
			return fail(fmt.Errorf("serbest mod kapatılınca WhatsApp numarası boş bırakılamaz (lisanssız kullanıcı iletişime geçemez)"))
		}
		err := mutateMode("serbest mod güncellendi", func(m Mode) Mode {
			return Mode{Serbest: serbest, WhatsApp: wa}
		})
		if err != nil {
			return fail(err)
		}
		if serbest {
			return map[string]any{"ok": true, "msg": "Serbest mod AÇIK: artık kimseden anahtar istenmeyecek (indiren herkes serbestçe kullanır)."}
		}
		return map[string]any{"ok": true, "msg": "Serbest mod KAPALI: artık herkesten anahtar istenecek; lisanssız kullanıcıya WhatsApp (" + wa + ") yönlendirmesi gösterilecek."}
	}))
	mux.HandleFunc("/api/release", api(func(r *http.Request) any {
		m, err := publishRelease(r.URL.Query().Get("emb") == "1")
		if err != nil {
			return fail(err)
		}
		return map[string]any{"ok": true, "msg": m}
	}))
	go http.Serve(ln, mux)
	u := fmt.Sprintf("http://%s/?t=%s", ln.Addr().String(), token)
	openApp(u)
	lastPing.Store(time.Now().Unix())
	for {
		time.Sleep(3 * time.Second)
		if time.Now().Unix()-lastPing.Load() > 25 {
			return
		}
	}
}

func openApp(u string) {
	for _, p := range []string{
		filepath.Join(os.Getenv("ProgramFiles(x86)"), "Microsoft", "Edge", "Application", "msedge.exe"),
		filepath.Join(os.Getenv("ProgramFiles"), "Microsoft", "Edge", "Application", "msedge.exe"),
		filepath.Join(os.Getenv("ProgramFiles"), "Google", "Chrome", "Application", "chrome.exe"),
		filepath.Join(os.Getenv("LOCALAPPDATA"), "Google", "Chrome", "Application", "chrome.exe"),
	} {
		if _, err := os.Stat(p); err == nil {
			exec.Command(p, "--app="+u, "--window-size=1000,800").Start()
			return
		}
	}
	openDefault(u)
}
