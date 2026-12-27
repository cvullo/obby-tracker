/* Obby Tracker.exe: starts the program in its own folder, without a text window. Built by build_launcher.sh */
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>
#include <stdio.h>

#define N 32768
static wchar_t dir[N], py[N], run[N], bat[N], ready[N], cmd[N * 2 + 32], py2[N];
static const wchar_t *NAME = L"Obby Tracker";

static BOOL has(const wchar_t *p) { DWORD a = GetFileAttributesW(p); return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY); }
static BOOL at(wchar_t *out, const wchar_t *name) { if (wcslen(dir) + wcslen(name) >= N) return FALSE; wcscpy(out, dir); wcscat(out, name); return TRUE; }
static int say(const wchar_t *t) { MessageBoxW(NULL, t, NAME, MB_OK | MB_ICONINFORMATION | MB_SETFOREGROUND); return 1; }

/* "Obby Tracker.exe --py ...": is Python itself, with this program's name and icon in Task Manager instead of Python's. OBBYHOST1 tells desktop.py that it can. */
__attribute__((used)) const char volatile MARK[] = "OBBYHOST1";
typedef int (*MAIN)(int, wchar_t **);
static wchar_t home[N], dll[N], text[N];

static int python(void) {
    int n = 0, i, a = 0, b = 0; wchar_t **v = CommandLineToArgvW(GetCommandLineW(), &n); wchar_t cfg[N], *k; char raw[8192]; DWORD got = 0; HANDLE f; HMODULE m; MAIN run_;
    if (!v || n < 3 || !at(cfg, L".venv\\pyvenv.cfg") || !at(py, L".venv\\Scripts\\pythonw.exe")) return 90;
    f = CreateFileW(cfg, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return 91;
    ReadFile(f, raw, sizeof raw - 1, &got, NULL); CloseHandle(f); raw[got] = 0; MultiByteToWideChar(CP_UTF8, 0, raw, -1, text, N);
    for (k = wcstok(text, L"\r\n"); k; k = wcstok(NULL, L"\r\n")) {
        if (!wcsncmp(k, L"home = ", 7)) wcscpy(home, k + 7);
        if (!wcsncmp(k, L"version = ", 10)) swscanf(k + 10, L"%d.%d", &a, &b);
    }
    if (!home[0] || !a || wcslen(home) + 32 >= N) return 92;
    swprintf(dll, N, L"%ls\\python%d%d.dll", home, a, b);
    m = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!m) return 93;
    run_ = (MAIN)(void *)GetProcAddress(m, "Py_Main");
    if (!run_) return 94;
    if (n == 3 && !wcscmp(v[2], L"--check")) return 0;
    SetEnvironmentVariableW(L"__PYVENV_LAUNCHER__", py);                  /* what .venv's own pythonw.exe does: use the packages in .venv */
    v[1] = py; for (i = 1; i < n; i++) v[i - 1] = v[i];
    v[n - 1] = NULL; return run_(n - 1, v);
}

int WINAPI wWinMain(HINSTANCE me, HINSTANCE prev, PWSTR args, int show) {
    STARTUPINFOW si; PROCESS_INFORMATION pi; DWORD n, code = 0; wchar_t *s;
    (void)me; (void)prev; (void)show;
    if (args && !wcscmp(args, L"--check")) return 0;                      /* only asked whether Windows lets it run */
    n = GetModuleFileNameW(NULL, dir, N); s = n && n < N ? wcsrchr(dir, L'\\') : NULL;
    if (!s) return say(L"Obby Tracker can't find its folder. Move it somewhere like Documents.");
    s[1] = 0;
    if (args && !wcsncmp(args, L"--py ", 5) && MARK[0]) return python();
    if (!at(py, L".venv\\Scripts\\pythonw.exe") || !at(run, L"run.py") || !at(bat, L"Start.bat") || !at(ready, L".venv\\ready")) return say(L"The folder's name is too long. Move Obby Tracker somewhere like Documents.");
    if (!has(run)) return say(L"Some of Obby Tracker's files are missing. Keep this in the Obby Tracker folder, and unzip the whole folder first.");
    SetCurrentDirectoryW(dir);
    if (!has(py) || !has(ready)) {                                        /* first start: Start.bat sets everything up */
        if (!has(bat)) return say(L"Start.bat is missing. Unzip the whole Obby Tracker folder again.");
        if ((INT_PTR)ShellExecuteW(NULL, L"open", bat, NULL, dir, SW_SHOWNORMAL) <= 32) return say(L"Setup couldn't be started. Double-click Start.bat instead.");
        return 0;
    }
    n = GetModuleFileNameW(NULL, py2, N); (void)n;
    wcscpy(cmd, L"\""); wcscat(cmd, py2); wcscat(cmd, L"\" --py --check");  /* can it be Python itself? Otherwise .venv's pythonw.exe is */
    ZeroMemory(&si, sizeof si); si.cb = sizeof si; code = 1;
    if (CreateProcessW(py2, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) { if (WaitForSingleObject(pi.hProcess, 5000) == WAIT_OBJECT_0) GetExitCodeProcess(pi.hProcess, &code); CloseHandle(pi.hThread); CloseHandle(pi.hProcess); }
    wcscpy(cmd, L"\""); if (!code) { wcscpy(py, py2); wcscat(cmd, py); wcscat(cmd, L"\" --py \""); } else { wcscat(cmd, py); wcscat(cmd, L"\" \""); }
    wcscat(cmd, run); wcscat(cmd, L"\""); code = 0;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    AllowSetForegroundWindow(ASFW_ANY);
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) return say(L"Obby Tracker couldn't be started. Double-click Start.bat to see why.");
    CloseHandle(pi.hThread);
    if (WaitForSingleObject(pi.hProcess, 4000) == WAIT_OBJECT_0 && GetExitCodeProcess(pi.hProcess, &code) && code) say(L"Obby Tracker stopped right away. Double-click Start.bat to see why.");
    CloseHandle(pi.hProcess);
    return 0;
}
