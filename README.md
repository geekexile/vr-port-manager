# VR Port Manager

![VR Port Manager](assets/vr-port-manager-library-header.png)

Looks after the data files of Dr Beef's VR ports, and of PreyVR, on the Steam Frame, and starts their games. Everything works in the headset, without typing. It is a companion made for these ports, not an official Dr Beef product.

- **Import:** copy anything into one folder on the Frame. The app recognizes the files, whatever they are called, and puts them where the port expects them.
- **Check:** see what a game is missing, whether its files are complete, and whether it is a version the port can use.
- **Remove:** free up space, one game or mod at a time.
- **Get add-ons:** download free expansions, map packs and mods.
- **Play:** pick a game, choose its settings and mods, press Play.

## Supported ports

| Port | Tested version | Games | Status |
| --- | --- | --- | --- |
| QuestZDoom | 1.6.x | Doom, Doom II, Heretic, Hexen and Deathkings, Strife, map packs, total conversions | Played from this app |
| QuakeQuest | 1.5.6 | Quake, both mission packs, mods | Played from this app |
| RazeXR | 1.0.0 | Duke Nukem 3D, Shadow Warrior, Blood, Redneck Rampage, Exhumed, NAM, World War II GI and add-ons | Played from this app |
| Quake3Quest | 1.2.0, patched (see below) | Quake III Arena, Team Arena, map packs and mods | Played from this app; mods from the game's own menu |
| JKXR | 1.2.0, patched (see below) | Jedi Outcast, Jedi Academy, single-player mods | Played from this app |
| Lambda1VR | 1.7.3 | Half-Life, Blue Shift, Opposing Force, mods without game code of their own | Played from this app; mods not tried yet |
| Doom3Quest | 1.4.8 | Doom 3, Resurrection of Evil, The Lost Mission, mods without game code of their own | Doom 3, Resurrection of Evil and the mods Classic Doom 3 and Phobos played from this app; the rest not tried yet |
| Quake2Quest | 1.1.1, patched (see below) | Quake II | Played from this app |
| RTCWQuest | 1.5.0, unreleased and patched (see below) | Return to Castle Wolfenstein (single player) | Played from this app |
| PreyVR (by Luboš Vonásek) | 1.2.4 | Prey (2006), with the bonus maps that come with the port | Played from this app, with the bonus map Altered Reality; the other bonus maps not tried yet |

Ports are added one at a time, after they have been tested on the Frame. They have to be installed with FramePort and started once; only installed ones are shown. The button at the top left switches between them.

## Importing files

Copy files, folders or zips to `VRPortDrop` in the Frame's home folder, for example from Windows:

```
scp -r "C:\Games\Quake" steamos@frame:VRPortDrop/
```

or from a Mac or Linux:

```
scp -r ~/Games/Quake steamos@frame:VRPortDrop/
```

Then open Files. New files appear there by themselves; press Import, or Import all.

- Nothing is overwritten. If a different version is already on the Frame, it moves to `VRPortDrop/Replaced`.
- Imported files leave the drop folder. Zips, and files the Frame already had, move to `VRPortDrop/Imported`. You can delete both folders whenever you like.
- Files nobody recognizes stay where they are.
- Remove, on the same page, deletes for good, after asking. Saved games and settings stay.

### What goes in

**QuestZDoom:** WAD, PK3, PK7, IPK3 and zipped mods. Base games go to `wads`, everything else to `mods`. Unknown base games show up under "Found on this Frame", unknown mods under "Your other files". Deathkings of the Dark Citadel (`HEXDD.WAD`) also needs Hexen; the engine only looks for that next to its own files, so the app gives `HEXEN.WAD` a second name there (a hard link, which takes no space).

The app knows which mods fit which game, mostly from the lists in Baggyg's QuestZDoom Launcher. A game only offers mods that work with it. Switching one on switches off the ones it clashes with, and brings along what it needs: Brutal Doom comes with its VR weapons and replaces the voxel monsters. Every base game also lists the map packs and conversions on your Frame that start from it. Your other files are always offered, because the app knows nothing about them.

**QuakeQuest:** `pak0.pak` and `pak1.pak` of the original Quake, `pak0.pak` of the mission packs (told apart by their maps), and mod folders. The files of the 2021 re-release don't work and are refused.

**RazeXR:**

| Folder | Game | Add-ons |
| --- | --- | --- |
| `duke` | Duke Nukem 3D: `DUKE3D.GRP` | `DUKEDC.GRP`, `VACATION.GRP`, `NWINTER.GRP` (Atomic Edition only) |
| `shadowwarrior` | Shadow Warrior: `SW.GRP` | Wanton Destruction: `WT.GRP`; Twin Dragon: `TD.GRP` or `TWINDRAG.GRP` |
| `blood` | Blood: all its files | Cryptic Passage: its files zipped as `cryptic.zip`, or loose in the same folder |
| `rampage` | Redneck Rampage: `REDNECK.GRP` | Route 66: its loose files, such as `GAME66.CON` |
| `ridesagain` | Rides Again: `REDNECK.GRP` | |
| `exhumed` | Exhumed (Powerslave): `STUFF.DAT`, `BOOK.MOV` | |
| `nam` | NAM: `NAM.GRP`, `GAME.CON` | |
| `ww2gi` | World War II GI: `WW2GI.GRP` | Platoon Leader: `PLATOONL.DAT` |

Blood, Exhumed and Route 66 consist of many files: copy the whole game folder.

**Quake3Quest:** `pak0.pk3` to `pak8.pk3` of Quake III Arena (the game refuses to start with only some of them), the whole `missionpack` folder of Team Arena, and PK3 files with maps, models or sounds. Those go to `baseq3`. A folder with a `description.txt` or with its own game code stays together as a mod. Mods bring their maps, models and sounds, but Quake3Quest always uses its own game rules.

The official Quake3Quest 1.2.0 doesn't run on the Frame: it crashes at the start, and with that fixed it still draws a broken picture. It was tested here with a rebuilt engine library that isn't published yet. Sharpness is set by this app at every start, so a change made in the game's own menu lasts until you quit.

**JKXR:** the PK3 files of the `GameData/base` folder of Jedi Outcast and Jedi Academy. Both games use the same file names, so they are told apart by what is in them; Outcast goes to `JK2/base` and Academy to `JK3/base`. A PK3 that could be for either is only taken from a folder with the game's name, such as `Jedi Academy`. Skins and sounds go to `base`, single-player mods with maps to a folder of their own. A mod's load list also shows the saved games of the game it belongs to, and loading one of those takes you to that game.

The official JKXR 1.2.0 runs on the Frame, but both games need the setting this app adds to get past the first loading screen, the right eye can shake after visits to a menu, and films that play inside a game are hard to look at. It was tested here with a rebuilt engine library that fixes the last two and isn't published yet. As with Quake3Quest, sharpness is set at every start.

**Lambda1VR:** the `valve` folder of Half-Life, and `bshift` and `gearbox` for Blue Shift and Opposing Force, which also need Half-Life. Copy the whole `Half-Life` folder of your Steam library, or just those three; the 2023 anniversary version works. Windows programs, saved games and PC settings stay behind in the drop folder. A mod folder with a `liblist.gam` is kept as a mod. An Android port can't use the game code that comes with a mod, only its own: that covers Half-Life, both expansions, They Hunger and Afraid of Monsters: Director's Cut. Other mods with code of their own, such as Counter-Strike, are refused.

Lambda1VR crashes while closing on the Frame, after everything has been saved. You may not notice.

**Doom3Quest:** `pak000.pk4` to `pak008.pk4` in the `base` folder of the original Doom 3, and the `d3xp` folder of Resurrection of Evil. Copy the whole `Doom 3` folder of your Steam library, or just those two. The BFG Edition's files don't work and are refused. The Lost Mission came with the BFG Edition, but those files don't work either: it needs the fan-made version for the original Doom 3, with an `lm_pak.pk4`. A folder with PK4 files is kept as a mod; mods with game code of their own are refused, except the ones Doom3Quest has support for (Classic Doom 3, Doom II for Doom 3, Phobos).

Screens in Doom3Quest's games are touch screens: stand close, look right at one until your hand points a finger, then tap it. In Classic Doom 3 a screen can stay black until you do. There is no use button: most doors open when you walk up to them.

If you face the wrong way when Doom3Quest starts, use the Frame's own recentering. Sharpness and smooth edges are in the game's VR options.

**Quake2Quest:** the `baseq2` folder of the original Quake II: `pak0.pak`, `pak1.pak` and `pak2.pak`, and its `video` folder with the films. Copy the whole `Quake 2` folder of your Steam library, or just that one. The port brings the demo along, and `pak0.pak` of the full game takes its place. The 2023 remaster's `pak0.pak` doesn't work and is refused, but its soundtrack does (`rerelease/baseq2/music`; the app gives the tracks the names the port looks for). Other numbered PAK files in a `baseq2` folder, such as sharper textures, are kept as add-ons. The mission packs and Capture the Flag need game code of their own, which the port doesn't have, so they are refused.

The official Quake2Quest 1.1.1 runs on the Frame, but flickering lights and gunfire wash out the picture, mostly in the right eye, and that eye can shake. It was tested here with rebuilt engine libraries that fix both and aren't published yet. In the game's menus, options with yes and no change with the stick to the left or right, not with a button. After switching on smooth turning, also move the "Turn Speed" slider once, or nothing changes. The port takes no options for sharpness or smooth edges, so this app doesn't offer them.

**RTCWQuest:** the `Main` folder of Return to Castle Wolfenstein: `pak0.pk3` and `sp_pak1.pk3` to `sp_pak4.pk3`. Copy the whole game folder of your Steam library, or just `Main`. The port brings the demo along, and `pak0.pk3` of the full game takes its place. The port only has the single-player game, so the multiplayer files (`mp_*.pk3`) are refused. PK3 files with single-player maps, and other PK3 files in a `Main` folder next to the game's own, are kept as add-ons (not tried yet). Mods with game code of their own are refused.

The official RTCWQuest 1.4.1 doesn't run on the Frame: it is a 32-bit app, and it crashes at the start. It was tested here with version 1.5.0, built from the port's public source, where it isn't released yet, with fixes for a crash at the start, a shaking right eye and the name of the `Main` folder. That build isn't published. The view can start in an odd place, and corrects itself. The port takes no options for sharpness or smooth edges.

**PreyVR:** `pak000.pk4` to `pak004.pk4` in the `base` folder of Prey (2006), with the 1.4 patch. Copy the whole game folder, or just `base`. The port brings its demo and seven files with bonus maps and sounds along itself, and puts them back when they are missing, so those aren't imported or offered for removal. Other PK4 files next to the game's own are kept as add-ons (not tried yet); the port can only start the maps in its own menu.

PreyVR reads no command line, so this app only starts it. The bonus maps are in the game's own main menu: choose Mods, the small button at the bottom right. It is hidden while a game is loaded. To open a door with a handle, step back and point your head at the handle until an empty hand comes up, then pull the trigger. Sharpness and smooth edges are in the game's options. It crashes while closing on the Frame, after everything has been saved. You may not notice.

## Getting add-ons

Most ports have a "Get add-ons" page. Press Download; several can wait in line, and Cancel stops one.

| Port | To download | Status |
| --- | --- | --- |
| QuestZDoom | 36 free games, map packs and mods | Several played |
| QuakeQuest | 11 episodes and map packs | Beyond Belief and Insomnia played, the others not tried yet |
| RazeXR | Wanton Destruction and Twin Dragon, the two free expansions of Shadow Warrior (needs the full US version 1.2) | Twin Dragon played, Wanton Destruction not tried yet |
| Quake3Quest | The 1.32 patch for Team Arena, which the Steam version lacks, and id Software's two free map packs for it | Team Arena played with the patch, the map packs not confirmed yet |
| Lambda1VR | Road of Destiny and Exodus, two small map packs for Half-Life. Each gets a folder of its own, apart from Half-Life's files | Road of Destiny played, Exodus not tried yet |
| JKXR, Doom3Quest | Only web addresses, see below | |

- Nothing is downloaded until you press the button, and the app contacts no server otherwise.
- Every file comes from where its maker or an archive offers it: the archives of gamers.org, Infania and Dukeworld, Quaddicted, GitHub and the makers' own sites. None of them are in this project.
- The app knows the size and SHA-256 checksum of every file. One that has changed since it was checked is refused, so a new version of a mod needs an update of this app.
- Only the files the app knows are taken from a download. A different version that is already on the Frame moves to `VRPortDrop/Replaced`.
- Downloads stop when you start a game or quit.

ModDB and JKHub don't allow programs to download from them. For those, the page has an "Open page" button that shows the site in your default browser: 39 more add-ons for Doom, 9 for Quake III, and a few places to look for Jedi Outcast, Jedi Academy and Doom 3. Put the file in the drop folder like any other. What you already have is listed as being on the Frame.

## Install or update

You need this project on your computer, Python 3.9 or newer with pip, and a Frame that is awake and that you can reach with `ssh steamos@frame`. Close VR Port Manager on the Frame first. Then, from this folder:

| Your computer | Command | With a specific SSH key | If it doesn't know the name `frame` |
| --- | --- | --- | --- |
| Windows | `.\tools\deploy.ps1` | `-Key <path>` | `-Frame steamos@<address>` |
| Mac or Linux | `sh tools/deploy.sh` | `-k <path>` | `-f steamos@<address>` |

The script builds the package, copies it to the Frame and adds "VR Port Manager" to the Steam library the first time, with its artwork. Pictures you chose yourself in Steam are kept.

**Restart Steam after the first install** (or reboot the Frame) to see the artwork: Steam only picks up new pictures when it starts. If the entry still has none, start VR Port Manager once, which adds any missing pictures, and restart Steam again.

Up to version 0.3 this app was called Frame Launcher. Your choices are taken along, and the old "Frame Launcher" library entry, which has no artwork, opens the new app until you remove it in Steam. After that, `~/Applications/frame-launcher` and `~/.local/share/frame-launcher` can go too.

| What it touches on the Frame | Where |
| --- | --- |
| The app | `~/Applications/vr-port-manager` |
| Your choices and the log | `~/.local/share/vr-port-manager` (`state.json`, `launcher.log`) |
| The drop folder | `~/VRPortDrop` |
| Its pictures in the Steam library | `~/.local/share/Steam/userdata/<account>/config/grid`, only for its own entry |
| Game data | only inside the ports' own data folders |
| Active setup of a port | its `commandline.txt`; the previous one is kept in `commandline.txt.bak`, your first one in `commandline.original.txt` |

The version is at the bottom of the side panel. Please include it, and the log, when you report a problem.

To remove the app, delete the first three and `~/.local/share/applications/vr-port-manager.desktop`, and remove the entry in Steam.

### Mac and Linux: testers wanted

The Mac and Linux installer is new. On Ubuntu 24.04 it builds the package and installs it in a test folder, and its SSH step works with a real Frame, but nobody has done the whole thing from a Linux computer yet, **and it has never run on a Mac**. If you have either and a Steam Frame, please try it and [open an issue](https://github.com/geekexile/vr-port-manager/issues/new) to say how it went, also when everything worked. Helpful to know:

- your system and its version (`sw_vers` on a Mac, `cat /etc/os-release` on Linux), and whether the Mac has an Apple or an Intel processor
- what `python3 --version` says
- the version of VR Port Manager at the bottom of its side panel, if you got that far
- what the script printed, if it failed. Take out names, addresses and folders you don't want to share: issues are public.

Feedback about the app itself is just as welcome there.

## How it works

It is a normal Linux app, not an Android one. On the Frame every Android app lives in its own container, so an Android app can't see or start a port, or reach its files. This one runs outside the containers: it writes the port's `commandline.txt`, if the port reads one, and asks Steam to start the port.

Everything about a port is in `ports/<id>.json`: package, data folder, games, mods, how to recognize its files. Its `style` picks the class in `portmanager/port.py` that finds the games and builds the command, and the functions in `portmanager/files.py` that recognize and check files: `doom` (`-iwad`, `-file`), `quake` and `quake3` (a folder per game), `quake2` and `rtcw` (one game, no arguments), `prey` (one game, no command line), `jedi` (two games, each with mods), `goldsrc` (Half-Life: a folder per game, `-game`), `doom3` (a folder per game, `fs_game`) or `raze` (`-gamegrp`). A port with other arguments needs a new style. `get` lists what can be downloaded (addresses, size, checksum, and the files to take from it), and `by_hand` what has to be fetched with a browser.

The app never runs podman (the ports' containers) directly, but through `systemd-run`: podman's first command after a boot leaves a helper process running, and Steam would count that as this app still being open.

Worth knowing about the command lines:

- Quality options come before the game switches: the option reader these ports share takes `-hipnotic --msaa 2` as one option and loses the 2.
- RazeXR accepts `--msaa` but does nothing with it, so "Smooth edges" isn't offered.
- RazeXR only looks at the file named with `-gamegrp`. An add-on also needs its base game found, so add-ons name the folder with `-secondary_path` and give `-gamegrp` just the file name.
- Lambda1VR accepts `--msaa` but does nothing with it either. It cuts its command line at every space, quotes or not, so mod folders with spaces are renamed on import.
- JKXR starts Jedi Academy when the letters `ja` are anywhere in its command line, so an Outcast mod with those in its folder name is refused.
- Doom3Quest saves its picture settings for good, also when they come from the command line, so this app leaves them to the game. Every game except Doom 3, Resurrection of Evil, Classic Doom 3 and Doom II is started on top of Resurrection of Evil (`fs_game_base d3xp`), as the game's own mod menu does.
- An untouched Quake, Raze or Half-Life game starts with the port's stock command; quality options are only added when you change them.

## Project layout

| Folder | What's in it |
| --- | --- |
| `portmanager` | The app: `app.py` (window), `port.py` (ports and command lines), `files.py` (data files), `fetch.py` (downloads), `steam.py`, and the interface in `qml` |
| `assets` | Icon and Steam library artwork |
| `ports` | One description per supported port |
| `tests` | Automated tests, and checks that click through the interface |
| `tools` | Building the package and installing it on the Frame |

`build` and `dist` are created by the build and aren't kept in Git.

## Tests

```
python -m unittest discover -s tests
python tests/ui_check.py <QuestZDoom folder> <QuakeQuest folder> <RazeXR folder> <Quake3Quest folder> <JKXR folder> <Lambda1VR folder> <Doom3Quest folder> <Quake2Quest folder> <RTCWQuest folder> <PreyVR folder> <screenshot folder>
python tests/ui_files_check.py <screenshot folder>
python tests/ui_get_check.py <screenshot folder>
```

The first needs only Python, and also checks that every default Doom setup equals the matching file in `tests/presets` (the presets of the `qzd` script). The other three need PySide6 and click through the real interface; the last two import, remove and download made-up files in a temporary folder, from a server on the same computer.

## License

[MIT](LICENSE). The package that gets built also contains Qt for Python (PySide6), which is downloaded from PyPI and comes under its own license (LGPL).

No game files or ports are included. The cover art in the app comes from the original launcher's `launcher_sprites` folder on your Frame, RazeXR's and JKXR's from their own `sprites` folders, and Quake's from FramePort. None of it is part of this app.
