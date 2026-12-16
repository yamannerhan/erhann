// EROAI Kurulum — tek dosyalik .exe: gomulu sihirbaz + paket; gecici klasore acip PowerShell sihirbazini gizli pencerede calistirir.
package main

import (
	_ "embed"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

//go:embed sihirbaz.ps1
var wizard []byte

//go:embed payload.b64
var payload []byte

func msg(text string) {
	u32 := syscall.NewLazyDLL("user32.dll")
	p := u32.NewProc("MessageBoxW")
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("EROAI Kurulum")
	p.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10)
}

func main() {
	dir, err := os.MkdirTemp("", "EROAI_Kurulum_")
	if err != nil {
		msg("Gecici klasor olusturulamadi: " + err.Error())
		return
	}
	defer os.RemoveAll(dir)
	pay := filepath.Join(dir, "paket.b64")
	if err := os.WriteFile(pay, payload, 0o600); err != nil {
		msg("Paket yazilamadi: " + err.Error())
		return
	}
	head := "$global:EroaiPayload = [IO.File]::ReadAllText('" + pay + "')\r\n"
	script := append([]byte{0xEF, 0xBB, 0xBF}, []byte(head)...)
	script = append(script, wizard...)
	ps := filepath.Join(dir, "sihirbaz.ps1")
	if err := os.WriteFile(ps, script, 0o600); err != nil {
		msg("Sihirbaz yazilamadi: " + err.Error())
		return
	}
	cmd := exec.Command("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-STA", "-File", ps)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if err := cmd.Run(); err != nil {
		if _, ok := err.(*exec.ExitError); !ok {
			msg("PowerShell baslatilamadi: " + err.Error())
		}
	}
}
