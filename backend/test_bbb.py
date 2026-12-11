"""Проверка на линковите од BigBlueButton, без интернет и со привремена база:  python3 backend/test_bbb.py"""
import io
import os
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(DATA_DIR=tmp.name, DB_PATH=str(Path(tmp.name) / "app.db"))

from app import youtube as yt                                             # noqa: E402  (по околината)

A, B = ("https://bbb.primer.mk/playback/presentation/2.3/" + c * 40 + "-1633348039366" for c in "ab")
OLD = "https://bbb.primer.mk/playback/presentation/2.0/playback.html?meetingId=" + "c" * 40 + "-1633348039366"
META = ('<recording><start_time>1633348039366</start_time><meeting name="АПС"/>'
        "<playback><duration>4733169</duration></playback></recording>").encode()


class Reply(io.BytesIO):
    length = 0


urls = []
yt.urllib.request.urlopen = lambda url, timeout: urls.append(url) or Reply(META)

# Повеќе линкови залепени во едно поле доаѓаат без нови редови, еден за друг; повторениот се брои еднаш
data, err = yt.listing(f"{A}?meetingId={A[-54:]}{B}\n{OLD} {A}")
assert not err and [e["id"] for e in data["entries"]] == [A, B, OLD]
assert data["entries"][0]["title"] == "АПС · 04.10.2021" and data["entries"][0]["duration"] == 4733
assert urls[2] == f"https://bbb.primer.mk/presentation/{'c' * 40}-1633348039366/metadata.xml"

# Измешани линкови: ниту еден не се губи, редоследот останува, а грешката кажува кој линк е лош
yt.yt_listing, real = lambda url: ({"title": "YT", "entries": [{"id": "dQw4w9WgXcQ"}]}, None), yt.yt_listing
assert [e["id"] for e in yt.listing(f"{B}\nhttps://youtu.be/dQw4w9WgXcQ\n\n{A}\n{B}")[0]["entries"]] == [B, "dQw4w9WgXcQ", A]
yt.yt_listing = real
assert "https://primer.mk/x" in yt.listing(f"{A}\nhttps://primer.mk/x")[1] and yt.listing("")[1]

for ok in (A, OLD, "dQw4w9WgXcQ"):
    assert yt.video_id(yt.watch_url(ok)) == ok
for bad in (A + "\"><script>", "javascript:alert(1)//" + A, "dQw4w9WgXcQ-predolgo", "kratko"):
    assert yt.video_id(yt.watch_url(bad)) != bad, bad

folder = Path(tmp.name)
Reply.length = 5
assert yt.bbb_audio(folder, A)[1] and not list(folder.glob("*.webm")), "прекинато симнување не смее да остане како готово"
Reply.length = 0
path, err = yt.bbb_audio(folder, A)
assert not err and path.read_bytes() == META
print("ok")
