import http.client
import tempfile
import threading
import unittest
from pathlib import Path

from review import review_server


class ReviewServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "review"
        self.folder = self.root / ("a" * 40 + "-r1")
        self.folder.mkdir(parents=True)
        (self.root / "index.html").write_text("Review")
        (self.folder / "demo-clean.mp4").write_bytes(b"0123456789")
        self.url = "/" + self.folder.name + "/demo-clean.mp4"
        self.server = review_server(self.root, 0)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, interval=None, method="GET"):
        client = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            client.request(method, path, headers={"Range": interval} if interval else {})
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_media_seeks(self):
        self.assertEqual(self.request("/?demo")[2], b"Review")
        status, headers, body = self.request(self.url, method="HEAD")
        self.assertEqual((status, headers["Content-Length"], headers["Accept-Ranges"], body),
                         (200, "10", "bytes", b""))
        for interval, span, expected in [
            ("3-5", "3-5", b"345"), ("7-", "7-9", b"789"),
            ("-2", "8-9", b"89"), ("8-100", "8-9", b"89"),
        ]:
            with self.subTest(interval=interval):
                status, headers, body = self.request(self.url, "bytes=" + interval)
                self.assertEqual((status, headers["Content-Range"], body),
                                 (206, f"bytes {span}/10", expected))
        for interval in ("10-", "4-1", "-0", "-", "0-1,5-6"):
            status, headers, body = self.request(self.url, "bytes=" + interval)
            self.assertEqual((status, headers["Content-Range"], body), (416, "bytes */10", b""))

    def test_no_directory_listing_or_private_files(self):
        private = self.root.parent / "queue.json"
        private.write_text("private")
        (self.folder / "link.txt").symlink_to(private)
        (self.folder / "hard.txt").hardlink_to(private)
        (self.folder / "extra.html").write_text("not a report")
        for path in ("/../queue.json", "/%2e%2e/queue.json", "/queue.json",
                     *("/" + self.folder.name + "/" + p for p in ("", "link.txt", "hard.txt", "extra.html"))):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 404)
