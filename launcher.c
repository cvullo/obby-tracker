/* Obby Tracker.exe: starts the program in its own folder, without a text window. Built by build_launcher.sh */
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

#define N 32768
static wchar_t dir[N], py[N], run[N], bat[N], ready[N], cmd[N * 2 + 16];
static const wchar_t *NAME = L"Obby Tracker";

static BOOL has(const wchar_t *p) { DWORD a = GetFileAttributesW(p); return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY); }
static BOOL at(wchar_t *out, const wchar_t *name) { if (wcslen(dir) + wcslen(name) >= N) return FALSE; wcscpy(out, dir); wcscat(out, name); return TRUE; }
static int say(const wchar_t *t) { MessageBoxW(NULL, t, NAME, MB_OK | MB_ICONINFORMATION | MB_SETFOREGROUND); return 1; }

int WINAPI wWinMain(HINSTANCE me, HINSTANCE prev, PWSTR args, int show) {
    STARTUPINFOW si; PROCESS_INFORMATION pi; DWORD n, code = 0; wchar_t *s;
    (void)me; (void)prev; (void)show;
    if (args && !wcscmp(args, L"--check")) return 0;                      /* only asked whether Windows lets it run */
    n = GetModuleFileNameW(NULL, dir, N); s = n && n < N ? wcsrchr(dir, L'\\') : NULL;
    if (!s) return say(L"Obby Tracker can't find its folder. Move it somewhere like Documents.");
    s[1] = 0;
    if (!at(py, L".venv\\Scripts\\pythonw.exe") || !at(run, L"run.py") || !at(bat, L"Start.bat") || !at(ready, L".venv\\ready")) return say(L"The folder's name is too long. Move Obby Tracker somewhere like Documents.");
    if (!has(run)) return say(L"Some of Obby Tracker's files are missing. Keep this in the Obby Tracker folder, and unzip the whole folder first.");
    SetCurrentDirectoryW(dir);
    if (!has(py) || !has(ready)) {                                        /* first start: Start.bat sets everything up */
        if (!has(bat)) return say(L"Start.bat is missing. Unzip the whole Obby Tracker folder again.");
        if ((INT_PTR)ShellExecuteW(NULL, L"open", bat, NULL, dir, SW_SHOWNORMAL) <= 32) return say(L"Setup couldn't be started. Double-click Start.bat instead.");
        return 0;
    }
    wcscpy(cmd, L"\""); wcscat(cmd, py); wcscat(cmd, L"\" \""); wcscat(cmd, run); wcscat(cmd, L"\"");
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    AllowSetForegroundWindow(ASFW_ANY);
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) return say(L"Obby Tracker couldn't be started. Double-click Start.bat to see why.");
    CloseHandle(pi.hThread);
    if (WaitForSingleObject(pi.hProcess, 4000) == WAIT_OBJECT_0 && GetExitCodeProcess(pi.hProcess, &code) && code) say(L"Obby Tracker stopped right away. Double-click Start.bat to see why.");
    CloseHandle(pi.hProcess);
    return 0;
}
