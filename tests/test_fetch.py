"""Downloading add-ons, from a small server on this computer, and what the catalogues say about them."""
import functools
import hashlib
import http.server
import json
import re
import threading
import unittest
from unittest import mock

from test_files import BSP, PAK0, PAK1, ROOT, Base, pak_of, wad, zip_of

from portmanager import fetch
from portmanager.port import PortError


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Download(Base):
    def setUp(self):
        super().setUp()
        self.web = self.home / "web"
        self.web.mkdir()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.web)))
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}/"
        self.stop = threading.Event()
        self.shares = []

    def offer(self, name, content, files, **more):
        (self.web / name).write_bytes(content)
        return {"id": "x", "title": "Thing", "from": "here", "urls": [self.base + name], "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(), "files": files, **more}

    def get(self, port, e):
        fetch.install(port, e, fetch.download(e, self.drop, self.shares.append, self.stop), self.drop)

    def refused(self, e, text, error=PortError):
        with self.assertRaisesRegex(error, text):
            fetch.download(e, self.drop, self.shares.append, self.stop)
        self.assertEqual(self.left(), [])

    def test_zip_arrives_and_only_what_the_catalogue_names(self):
        e = self.offer("av.zip", zip_of({"AV.WAD": wad(), "AVMOVFIX.WAD": wad(b"PWAD", "A"), "av.txt": b"hello"}), ["mods/AV.WAD"])
        self.assertFalse(fetch.have(self.doom, e))
        self.get(self.doom, e)
        self.assertTrue(fetch.have(self.doom, e))
        self.assertEqual(self.tree(self.doom), ["mods/AV.WAD"])
        self.assertEqual(self.left(), [])
        self.assertEqual(self.shares[-1], 1)

    def test_loose_file_and_zip_that_stays_whole(self):
        self.get(self.doom, self.offer("legend-of-doom.pk3", zip_of({"zscript.txt": b"x"}), ["mods/legend-of-doom.pk3"]))
        self.get(self.doom, self.offer("HacX.zip", zip_of({"zscript.txt": b"x"}), ["mods/HacX.zip"]))
        self.assertEqual(self.tree(self.doom), ["mods/HacX.zip", "mods/legend-of-doom.pk3"])

    def test_quake_pack_gets_its_folder_title_and_start_map(self):
        self.put("id1/pak0.pak", PAK0, self.quake.data)
        e = self.offer("zendar1d.zip", zip_of({"pak0.pak": pak_of({"progs.dat": b"x", "maps/zendar.bsp": BSP}), "run.exe": b"x"}),
                       ["zendar/"], save="zendar.zip")
        self.assertEqual(self.quake.lacks(e), ["Quake, other episodes"])
        self.get(self.quake, e)
        self.assertEqual(self.tree(self.quake), ["id1/pak0.pak", "zendar/pak0.pak"])
        self.assertTrue(self.quake.game("folder:zendar")["missing"])
        self.put("id1/pak1.pak", PAK1, self.quake.data)
        g = self.quake.game("folder:zendar")
        self.assertEqual(g["title"], "The Horde of Zendar")
        self.assertEqual(self.quake.command(g, {"supersampling": 1.3, "msaa": 1}), "quake -game zendar +map zendar")
        self.assertIn("Quake mod: The Horde of Zendar", [t for t, _ in self.quake.sets()])

    def test_another_version_is_kept(self):
        self.put("mods/sid.wad", wad(b"PWAD", "OLD"), self.doom.data)
        self.get(self.doom, self.offer("sid.zip", zip_of({"sid.wad": wad()}), ["mods/sid.wad"]))
        self.assertEqual(self.left(), ["Replaced/QuestZDoom/mods/sid.wad"])

    def test_changed_or_damaged_file_is_refused(self):
        e = self.offer("a.zip", b"x" * 1000, ["mods/a.wad"])
        (self.web / "a.zip").write_bytes(b"y" * 1000)
        self.refused(e, "isn't the file that was checked")
        (self.web / "a.zip").write_bytes(b"x" * 1001)
        self.refused(e, "isn't the file that was checked")

    def test_next_address_when_one_fails(self):
        e = self.offer("sid.zip", zip_of({"sid.wad": wad()}), ["mods/sid.wad"])
        (self.web / "bad.zip").write_bytes(b"x" * e["size"])
        e["urls"] = [self.base + "gone.zip", self.base + "bad.zip", *e["urls"]]
        e["save"] = "sid.zip"
        self.get(self.doom, e)
        self.assertEqual(self.tree(self.doom), ["mods/sid.wad"])

    def test_server_problems_are_explained(self):
        e = self.offer("a.zip", b"x", ["mods/a.wad"])
        self.refused({**e, "urls": [self.base + "gone.zip"]}, "couldn't be downloaded from here.*\n\nThe server answered 404")
        self.refused({**e, "urls": ["http://127.0.0.1:9/a.zip"]}, "couldn't be downloaded")

    def test_cancel_and_no_room_leave_nothing(self):
        e = self.offer("a.zip", b"x" * 500000, ["mods/a.wad"])
        with self.assertRaises(fetch.Cancelled):
            fetch.download(e, self.drop, lambda share: self.stop.set(), self.stop)
        self.assertEqual(self.left(), [])
        self.stop.clear()
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1000)):
            self.refused(e, "enough room")

    def test_wrong_content_is_reported(self):
        e = self.offer("a.zip", zip_of({"b.wad": wad()}), ["mods/a.wad"])
        with self.assertRaisesRegex(PortError, "weren't found"):
            self.get(self.doom, e)
        self.assertEqual((self.tree(self.doom), self.left()), ([], []))

    def test_waiting_downloads_are_not_offered_for_import_and_get_cleaned(self):
        self.put(f"{fetch.FOLDER}/x/scythe2.wad", wad())
        self.assertEqual((self.scan(), self.unknown), ({}, []))
        fetch.clean(self.drop)
        self.assertEqual(self.left(), [])

    def test_what_else_is_needed(self):
        def lacks(entry_id):
            return self.doom.lacks(fetch.entry(self.doom, entry_id))
        self.assertEqual(lacks("av"), ["Doom II"])
        self.assertEqual(lacks("freedoom"), [])
        self.assertEqual(lacks("wheel"), [])
        self.put("wads/DOOM2.WAD", wad(b"IWAD"), self.doom.data)
        self.assertEqual(lacks("av"), [])
        self.assertEqual(lacks("brvr"), ["Brutal Doom"])
        self.assertEqual(lacks("zblood"), ["VR weapons for ZBlood"])


class Catalogue(unittest.TestCase):
    def test_entries_are_complete(self):
        for path in (ROOT / "ports").glob("*.json"):
            spec = json.loads(path.read_text(encoding="utf-8"))
            groups = {g["id"] for g in spec.get("get_groups", [])}
            entries = spec.get("get", [])
            self.assertEqual(len({e["id"] for e in entries}), len(entries))
            for e in entries:
                with self.subTest(path.stem, entry=e["id"]):
                    self.assertRegex(e["id"], r"^\w+$")
                    self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                    self.assertIn(e["group"], groups)
                    self.assertTrue(e["size"] > 0 and e["files"] and e["from"] and e["title"])
                    for u in e["urls"]:
                        self.assertRegex(u, r"^https?://[\w./-]+$")
                        self.assertNotRegex(u, r"moddb|youfailit")  # they don't allow this
            for e in spec.get("by_hand", []):
                self.assertTrue(re.match(r"moddb\.com/(downloads|addons)/start/\d+$", e["page"]) and e["files"] and e["title"])


if __name__ == "__main__":
    unittest.main()
