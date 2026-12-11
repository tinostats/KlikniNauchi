"""Задачи со код во лекциите: ЕДНО компајлирање, па сите тестови, преку јавни API без клуч.

Прво Compiler Explorer (godbolt.org, 1–5 s), а ако не одговара Wandbox (побавен и често преоптоварен).
И двата примаат еден влез по повик. Затоа заедно со кодот оди мал „водач“ што го пушта веќе компајлираниот код
одново за секој тест, во посебен процес. Очекуваните излези не излегуваат од серверот: се споредуваат тука.
Нов јазик = водач + ред во LANGS и во GODBOLT.
"""
import http.client
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

GODBOLT_API = "https://godbolt.org/api/compiler/%s/compile"
WANDBOX_API = "https://wandbox.org/api/compile.json"
SECONDS = 5                # по тест
MAX_CODE = 50_000
UNAVAILABLE = (OSError, http.client.HTTPException, ValueError)      # ниту еден сервис не одговара или вратија нешто друго
MAX_OUT = 20_000           # по тест

# Водачите читаат влез по ред како „x<hex>“, а пишуваат по ред „KN <излезен код, -1 = истече времето> <hex излез> <hex грешки>“.
JAVA = """
import java.io.*; import java.nio.file.*; import java.util.*; import java.util.concurrent.TimeUnit;
class KnRunner {
  static String hex(Path p) throws IOException {
    try (InputStream s = Files.newInputStream(p)) { return "x" + HexFormat.of().formatHex(s.readNBytes(%(max)d)); }
  }
  public static void main(String[] a) throws Exception {
    List<Process> ps = new ArrayList<>(); List<Path> outs = new ArrayList<>(), errs = new ArrayList<>();
    for (String line : new String(System.in.readAllBytes()).split("\\n")) {
      Path in = Files.createTempFile("kn", "i"), out = Files.createTempFile("kn", "o"), err = Files.createTempFile("kn", "e");
      Files.write(in, HexFormat.of().parseHex(line.trim().substring(1)));
      outs.add(out); errs.add(err);
      ps.add(new ProcessBuilder(System.getProperty("java.home") + "/bin/java", "-Xshare:auto", "-XX:TieredStopAtLevel=1", "-XX:+UseSerialGC",
          "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8", "-cp", System.getProperty("java.class.path"), "kn.%(cls)s")
          .redirectInput(in.toFile()).redirectOutput(out.toFile()).redirectError(err.toFile()).start());
    }
    long end = System.nanoTime() + %(sec)dL * 1000000000L;      // тестовите одат паралелно: JVM-от бавно се вклучува
    for (int i = 0; i < ps.size(); i++) {
      boolean done = ps.get(i).waitFor(end - System.nanoTime(), TimeUnit.NANOSECONDS);
      if (!done) ps.get(i).destroyForcibly().waitFor();
      System.out.println("KN " + (done ? ps.get(i).exitValue() : -1) + " " + hex(outs.get(i)) + " " + hex(errs.get(i)));
    }
  }
}
"""

# Java на godbolt.org: таму JVM-от не смее да пушти друг процес, па секој тест е посебен повик (компајлираното останува зачувано).
# Своја нишка: нивниот JVM има стек од 136 KB, премалку за рекурзија.
JAVA_ONE = """
import java.io.*; import java.nio.charset.StandardCharsets; import java.util.*;
class KnRunner {
  public static void main(String[] a) throws Exception {
    System.setOut(new PrintStream(new FileOutputStream(FileDescriptor.out), true, StandardCharsets.UTF_8));
    System.setErr(new PrintStream(new FileOutputStream(FileDescriptor.err), true, StandardCharsets.UTF_8));
    Thread t = new Thread(null, () -> {
      try {
        var m = Class.forName("kn.%(cls)s").getDeclaredMethod("main", String[].class);
        m.setAccessible(true); m.invoke(null, (Object) new String[0]);
      } catch (Throwable e) {
        Throwable c = e instanceof java.lang.reflect.InvocationTargetException ? e.getCause() : e;
        c.setStackTrace(Arrays.stream(c.getStackTrace()).filter(f -> !f.getClassName().matches("KnRunner.*|java.lang.Thread|.*[.]reflect[.].*")).toArray(StackTraceElement[]::new));
        System.err.print("Exception in thread \\"main\\" "); c.printStackTrace(); System.exit(1);
      }
    }, "main", 1 << 20);
    t.start(); t.join(%(sec)d * 1000L);
    if (t.isAlive()) Runtime.getRuntime().halt(124);
  }
}
"""

# Таму смее најмногу 13 нишки, а JVM-от сам ги зема сите: без овие опции нема место ни за една наша.
JAVA_FLAGS = ("-XX:TieredStopAtLevel=1 -XX:CICompilerCount=1 -XX:ActiveProcessorCount=1 -XX:-UseNotificationThread"
              " -Xrs -XX:-StartAttachListener -XX:+DisableAttachMechanism")

# C и C++: се извршува пред main; секое дете само продолжува во main на корисникот
C = """
#include <stdio.h>
#include <stdlib.h>
#include <signal.h>
#include <unistd.h>
#include <sys/wait.h>
static void hex(FILE *f) {
  int c, n = 0; rewind(f); putchar(' '); putchar('x');
  while (n++ < %(max)d && (c = fgetc(f)) != EOF) printf("%%02x", c);
}
__attribute__((constructor)) static void kn_run(void) {
  static char b[1 << 20]; size_t n = 0; ssize_t r; char *p = b;
  while (n < sizeof b - 1 && (r = read(0, b + n, sizeof b - 1 - n)) > 0) n += r;
  while (*p == 'x') {
    FILE *in = tmpfile(), *out = tmpfile(), *err = tmpfile(); unsigned v; int st;
    for (p++; *p && *p != '\\n'; p += 2) { sscanf(p, "%%2x", &v); fputc(v, in); }
    if (*p) p++;
    fflush(in); fflush(stdout); lseek(fileno(in), 0, SEEK_SET);
    pid_t pid = fork();
    if (!pid) { dup2(fileno(in), 0); dup2(fileno(out), 1); dup2(fileno(err), 2); alarm(%(sec)d); return; }
    waitpid(pid, &st, 0);
    printf("KN %%d", WIFEXITED(st) ? WEXITSTATUS(st) : WTERMSIG(st) == SIGALRM ? -1 : 128 + WTERMSIG(st));
    hex(out); hex(err); putchar('\\n');
    fclose(in); fclose(out); fclose(err);
  }
  fflush(stdout); _exit(0);
}
"""

PYTHON = """
import subprocess, sys
compile(open("main.py", encoding="utf-8").read(), "main.py", "exec")
for line in sys.stdin.read().split():
    try:
        p = subprocess.run([sys.executable, "main.py"], input=bytes.fromhex(line[1:]), capture_output=True, timeout=%(sec)d)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        code, out, err = -1, e.stdout or b"", e.stderr or b""
    print("KN", code, "x" + out[:%(max)d].hex(), "x" + err[:%(max)d].hex())
"""


def _java(code, runner):
    # Wandbox ја пушта првата класа по азбука во папката, па кодот оди во свој пакет (во ист ред: броевите на редовите остануваат)
    code = "package kn; " + re.sub(r"^(\s*)package\s[^;]*;", r"\1", code)
    m = re.search(r"\bpublic\s+(?:final\s+)?class\s+(\w+)", code)
    if not m:                              # без public: последната класа пред main
        head = re.split(r"\bvoid\s+main\s*\(", code)[0]
        m = (re.findall(r"\bclass\s+(\w+)", head) or [None])[-1]
    cls = m if isinstance(m, str) else m.group(1) if m else "Main"
    return {"compiler": "openjdk-jdk-22+36", "code": runner % {"cls": cls, "sec": SECONDS, "max": MAX_OUT},
            "compiler-option-raw": f"-J-Dstderr.encoding=UTF-8\n-J-Dstdout.encoding=UTF-8\nkn/{cls}.java", "codes": [{"file": f"kn/{cls}.java", "code": code}]}


def _c(compiler, ext):
    return lambda code, runner: {"compiler": compiler, "code": code, "compiler-option-raw": f"runner.{ext}\n-O1",
                                 "codes": [{"file": f"runner.{ext}", "code": runner % {"sec": SECONDS, "max": MAX_OUT}}]}


def _python(code, runner):
    return {"compiler": "cpython-3.13.18", "code": runner % {"sec": SECONDS, "max": MAX_OUT}, "codes": [{"file": "main.py", "code": code}]}


LANGS = {"java": (_java, JAVA), "cpp": (_c("gcc-13.2.0", "cc"), C), "c": (_c("gcc-13.2.0-c", "c"), C), "python": (_python, PYTHON)}
GODBOLT = {"java": ("java2202", "java", JAVA_ONE), "cpp": ("g132", "c++", C), "c": ("cg132", "c", C), "python": ("python313", "python", PYTHON)}


def _post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _result(output, error, n):
    runs = re.findall(r"^KN (-?\d+) x([0-9a-f]*) x([0-9a-f]*)$", output, re.M)
    if len(runs) == n:
        return [(int(c), *(bytes.fromhex(h).decode("utf-8", "replace") for h in (o, e))) for c, o, e in runs], None
    return None, (error or "Кодот не се изврши.").replace("kn/", "")[:6000]


def _hex(inputs):
    return "".join(f"x{i.encode().hex()}\n" for i in inputs)


def _godbolt(language, code, inputs):
    compiler, lang, runner = GODBOLT[language]
    b = LANGS[language][0](code, runner)
    flags = b.get("compiler-option-raw", "").replace("\n", " ") + (" -fdiagnostics-color=never" if language in ("c", "cpp") else "")

    env = [{"name": "env", "options": [{"name": "_JAVA_OPTIONS", "value": JAVA_FLAGS}]}] if language == "java" else []

    def text(lines):
        return "\n".join(x["text"] for x in lines or [])

    def run(stdin):
        d = _post(GODBOLT_API % compiler, {
            "source": b["code"], "lang": lang, "allowStoreCodeDebug": False,
            "files": [{"filename": f["file"], "contents": f["code"]} for f in b["codes"]],
            "options": {"userArguments": flags, "executeParameters": {"args": [], "stdin": stdin, "runtimeTools": env},
                        "compilerOptions": {"executorRequest": True}, "filters": {"execute": True}}}, 30)
        built = d.get("buildResult") or {}
        if not d.get("didExecute") and not built.get("code"):
            raise OSError("godbolt.org не го изврши кодот")
        return d, text(built.get("stderr")) or "Кодот не се компајлира."

    if language != "java":
        d, build_error = run(_hex(inputs))
        if d.get("truncated"):             # до 32 KB по повик; Wandbox прима повеќе
            raise OSError("предолг излез за godbolt.org")
        return _result(text(d.get("stdout")), text(d.get("stderr")) if d.get("didExecute") else build_error, len(inputs))

    first, build_error = run(inputs[0])
    if not first.get("didExecute"):
        return _result("", build_error, len(inputs))
    with ThreadPoolExecutor() as pool:     # веќе е компајлирано: другите само се извршуваат
        done = [first, *(d for d, _ in pool.map(run, inputs[1:]))]
    runs = []
    for d in done:
        out, err = text(d.get("stdout")), re.sub(r"^Picked up _JAVA_OPTIONS.*\n?", "", text(d.get("stderr")))
        if "unable to create native thread" in err:      # програма со повеќе нишки; Wandbox дозволува
            raise OSError("премалку нишки на godbolt.org")
        runs.append((-1 if d.get("timedOut") or d.get("code") == 124 else d.get("code"), out[:MAX_OUT], err[:MAX_OUT]))
    return runs, None


def _wandbox(language, code, inputs):
    build, runner = LANGS[language]
    res = _post(WANDBOX_API, build(code, runner) | {"stdin": _hex(inputs)}, 60)
    error = res.get("compiler_error") or res.get("program_error") or res.get("signal")
    if "OCI runtime error" in (error or ""):       # преоптоварен е: не е грешка во кодот
        raise OSError(error)
    return _result(res.get("program_output") or "", error, len(inputs))


def execute(language, code, inputs):
    """Едно компајлирање, па програмата за секој влез → ([(излезен код, излез, грешки)], грешка при компајлирање).
    UNAVAILABLE ако не е достапен ниту godbolt.org ниту wandbox.org."""
    try:
        return _godbolt(language, code, inputs)
    except UNAVAILABLE as e:
        print(f"godbolt.org: {e}; пробувам wandbox.org", flush=True)
        return _wandbox(language, code, inputs)


ALIASES = {"c++": "cpp", "cc": "cpp", "py": "python", "python3": "python"}


def normalize(raw):
    """Задачата како што ја напишал моделот → {language, starter, solution, tests: 3 × {input, output}}, или None ако не е употреблива.
    Првите два теста се примери, третиот е скриен."""
    if not isinstance(raw, dict):
        return None
    lang = str(raw.get("language") or "").strip().lower()
    lang = ALIASES.get(lang, lang)
    tests = [{"input": str(t.get("input") or ""), "output": str(t["output"])} for t in raw.get("tests") or []
             if isinstance(t, dict) and t.get("output") is not None][:3]
    if lang not in LANGS or len(tests) < 3:
        return None
    return {"language": lang, "starter": str(raw.get("starter") or ""), "solution": str(raw.get("solution") or ""), "tests": tests}


def verified(raw):
    """`normalize` + очекуваните излези од вистинско извршување на решението: моделот знае да згреши кога смета напамет."""
    task = normalize(raw)
    if not task or not task["solution"].strip():
        return task
    try:
        runs, err = execute(task["language"], task["solution"], [t["input"] for t in task["tests"]])
    except UNAVAILABLE as e:
        runs, err = None, e
    if runs and all(code == 0 for code, _, _ in runs):
        for t, (_, out, _) in zip(task["tests"], runs):
            t["output"] = out
    else:
        print(f"задача со код: решението не е проверено ({err or runs})", flush=True)
    return task


def public(task):
    """Она што смее да го види прелистувачот: без решението и без скриениот тест."""
    return {"language": task["language"], "starter": task["starter"], "tests": task["tests"][:2]}


def same(a, b):
    def clean(s):
        return [line.rstrip() for line in s.rstrip().splitlines()]
    return clean(a) == clean(b)


def check(task, code):
    """Кодот на корисникот врз трите теста → {error} (не се компајлира) или {tests}; за скриениот само дали поминал."""
    runs, err = execute(task["language"], code, [t["input"] for t in task["tests"]])
    if err:
        return {"error": err}
    out = []
    for i, (t, (status, got, stderr)) in enumerate(zip(task["tests"], runs)):
        r = {"ok": status == 0 and same(got, t["output"]), "timeout": status == -1, "crash": status not in (0, -1)}
        out.append(r | ({"hidden": True} if i == 2 else {"got": got[:4000], "stderr": stderr.replace("at kn.", "at ")[:4000]}))
    return {"tests": out}
