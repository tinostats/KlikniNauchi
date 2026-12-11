"""Проверка на задачите со код, без интернет:  python3 backend/test_coding.py
Со `--online` и вистинско извршување на godbolt.org и wandbox.org за секој јазик."""
import io
import json
import sys

from app import coding

TASK = {"language": "C++", "starter": "int main(){}", "solution": "resenie",
        "tests": [{"input": "1", "output": "1\n"}, {"input": "2", "output": 2}, {"input": "tajno", "output": "3"}, {"output": "visok"}]}
task = coding.normalize(TASK)
assert task["language"] == "cpp" and [t["output"] for t in task["tests"]] == ["1\n", "2", "3"]
for bad in (None, [], TASK | {"language": "cobol"}, TASK | {"tests": TASK["tests"][:2]}, TASK | {"tests": "x"}):
    assert coding.normalize(bad) is None
seen = json.dumps(coding.public(task))
assert "tajno" not in seen and "resenie" not in seen, "скриениот тест и решението не одат во прелистувачот"

sent = []


def lines(s):
    return [{"text": x} for x in s.splitlines()]


def godbolt(output, compiler_error=""):
    def urlopen(req, timeout):
        sent.append(json.loads(req.data))
        return io.BytesIO(json.dumps({"code": 0, "didExecute": not compiler_error, "stdout": lines(output), "stderr": [],
                                      "buildResult": {"code": int(bool(compiler_error)), "stderr": lines(compiler_error)}}).encode())
    coding.urllib.request.urlopen = urlopen


def wandbox(**res):                        # godbolt.org не одговара
    def urlopen(req, timeout):
        if "godbolt" in req.full_url:
            raise OSError("503")
        return io.BytesIO(json.dumps(res).encode())
    coding.urllib.request.urlopen = urlopen


real = coding.urllib.request.urlopen
hexed = lambda s: "x" + s.encode().hex()                                  # noqa: E731
godbolt(f"KN 0 {hexed('1  ')} x\nKN -1 x x\nKN 0 {hexed('tajno 9')} {hexed('tajno')}\n")
res = coding.check(task, "kod")["tests"]
assert len(sent) == 1, "едно компајлирање за сите тестови"
assert [r["ok"] for r in res] == [True, False, False] and res[1]["timeout"]
assert res[2] == {"ok": False, "timeout": False, "crash": False, "hidden": True}, "за скриениот само дали поминал"
godbolt("", compiler_error="prog.cc:1: error")
assert coding.check(task, "kod") == {"error": "prog.cc:1: error"}
wandbox(compiler_error="prog.cc:2: error")
assert coding.check(task, "kod") == {"error": "prog.cc:2: error"}, "резервата"
wandbox(program_error="Error: OCI runtime error: crun: clone: Resource temporarily unavailable\n")
try:
    coding.check(task, "kod")
    raise AssertionError("преоптоварен Wandbox не е грешка во кодот")
except coding.UNAVAILABLE:
    pass
godbolt("KN 0 x37 x\nKN 0 x38 x\nKN 0 x39 x\n")
assert [t["output"] for t in coding.verified(TASK)["tests"]] == ["7", "8", "9"], "излезите се од решението, не од моделот"
godbolt("KN 0 x37 x\nKN 1 x x\nKN 0 x39 x\n")
assert coding.verified(TASK)["tests"] == task["tests"]

for src, cls in (("package a.b;\nimport java.util.*;\npublic class Zbir { }", "Zbir"), ("class Pom {}\nclass Glavna { public static void main(String[] a){} }", "Glavna"), ("", "Main")):
    body = coding._java(src, coding.JAVA)
    assert body["codes"][0]["file"] == f"kn/{cls}.java" and f'"kn.{cls}"' in body["code"]
    assert body["codes"][0]["code"].count("package") == 1 and body["codes"][0]["code"].count("\n") == src.count("\n")

if "--online" in sys.argv:
    coding.urllib.request.urlopen = real
    for lang, src in {
        "java": "import java.util.*;\npublic class Main { static Scanner s = new Scanner(System.in); public static void main(String[] a) { System.out.println(\"ш\" + s.nextInt() * 2); } }",
        "cpp": "#include <iostream>\nint main() { int n; std::cin >> n; std::cout << \"ш\" << n * 2; }",
        "c": "#include <stdio.h>\nint main(void) { int n; scanf(\"%d\", &n); printf(\"ш%d\", n * 2); return 0; }",
        "python": "print('ш' + str(int(input()) * 2))"}.items():
        for service in (coding._godbolt, coding._wandbox):
            try:
                runs, err = service(lang, src, ["1", "2", "3"])
            except coding.UNAVAILABLE as e:
                print(lang, service.__name__, "НЕДОСТАПЕН:", e, flush=True)
                continue
            assert not err and [(c, o.strip()) for c, o, _ in runs] == [(0, "ш2"), (0, "ш4"), (0, "ш6")], (lang, err, runs)
            print(lang, service.__name__, "ok", flush=True)
print("ok")
