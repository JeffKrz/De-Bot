# Own sounds

Replacing the robot's voice prompts with own sounds. Valid for firmware 1.4.9 with
`connectivity` installed. No audio files are included in this repository.

## Replacing a prompt

Each prompt is one file on the robot: `/data/music/DE/default/<n>.ogg`, `DE` being the language.
Look up the number in [Prompts](#prompts).

1. **Back up the originals.** `backup/` is ignored by git:

   ```sh
   mkdir -p backup/audio && ssh deebot 'tar cf - -C /data/music DE' | tar xf - -C backup/audio
   ```

2. **Prepare the sound** as Ogg Vorbis, see [Formats](#formats). Keep it short and cut off silence at the
   end: while a file plays, later prompts are dropped, and silence counts too.

3. **Copy it over the prompt**, here the one for the start of a room cleaning:

   ```sh
   ssh deebot 'cat > /data/music/DE/default/178.ogg && sync' < my-sound.ogg
   ```

   It takes effect at once, no restart needed.

4. **Play it** without starting the robot:

   ```sh
   ssh deebot "mdsctl audio0 '{\"todo\":\"audio\",\"cmd\":\"play\",\"file_number\":178}'"
   ```

To restore a prompt, copy the original from the backup back in the same way.

## Volume

All prompts play at volume 100, `VOLUME` in `connectivity/robot.py`. For single prompts create
`/data/connectivity/data/volumes.json` on the robot. It stays there when `connectivity` is updated
and takes effect at once:

```sh
ssh deebot 'cat > /data/connectivity/data/volumes.json' <<< '{"119": 20, "31": 60}'
```

The scale is linear; 20 to 150 were tested.

## Prompts

Several files contain the same sentence. The table shows the ones the firmware uses. Codes 4, 5, 14,
19, 20, 24, 32, 36, 47, 51, 52 and 55 are verified, the others *(from code)*. All were triggered by
hand, not by the real event.

| Event | File | Code |
|---|---|---|
| start: everything | 176 | 19 |
| start: zone | 177 | 47 |
| start: rooms | 178 | 20 |
| searching for the position | 55 | 37 |
| start after finding the position | 213 | 68 |
| start with a new map, position not found | 214 | 69 |
| pause | 65 | 29 |
| resume | 209, 108 | 22, 45 |
| canceled | 211 | 49 |
| finished, returning | 180 | 14 |
| returning to the station | 117 | 24 |
| return canceled | 118 | 50 |
| charging starts | 119 | 51 |
| charging, cleaning continues afterwards | 208 | 54 |
| battery low, returning | 73 | 9 |
| station not found | 215 | 52 |
| cannot return, needs help | 120 | 25 |
| main brush blocked | 31 | 32 |
| side brush blocked | 48 | 36 |
| wheel blocked | 4 | 4 |
| bumper stuck | 124 | 55 |
| robot stuck | 122 | 5 |
| lifted | 3 | 3 |
| dust box missing | 6 | 6 |
| cliff sensors dirty | 35 | 33 |
| lidar blocked | 125 | 10 |
| mop plate attached | 84 | 44 |

80, 81, 82, 103 and 104 also say "Beginn der Reinigung", but are not used for these starts.

## Formats

The FFmpeg build on the robot is reduced to a few formats *(from code)*:

| Format | Playable |
|---|---|
| Ogg Vorbis | yes, verified up to 44.1 kHz stereo; stock prompts are mono, 16 or 24 kHz |
| WAV, 16 bit PCM or A-law | yes *(untested)* |
| MP3 | no: the container is read, but there is no decoder |
| AAC, Opus, FLAC | no |

Output is always 16 kHz mono, so higher sample rates bring nothing. Prompts need the name `.ogg`.
Converting with FFmpeg *(untested)*:

```sh
ffmpeg -i input.mp3 -ac 1 -ar 16000 -c:a libvorbis my-sound.ogg
```

## How it works

Sound chip RK809, ALSA card 0. The stock service `audioDaemon` owns playback, is independent of
`medusa` and keeps running with `connectivity`. Configuration: `/etc/conf/audio_daemon.conf`; socket:
`/tmp/audio_daemon.sock`.

`deebot` publishes an internal code on `/audio/AudioPlayNew`, translates it into a file number and
sends that on `/audio/AudioPlayControl`. `connectivity` then plays the file.

| Topic | md5 | Content |
|---|---|---|
| `/audio/AudioPlayNew` | `3792a364fc705d8dae4f11beedc502ae` | `u32` 0 (play), `u32` code |
| `/audio/AudioPlayControl` | `56bc79f557e4c4bbb08a6196528f23dc` | `u32[]` file numbers |

Any file on the robot can be played directly:

```sh
ssh deebot 'netmon_ctl -s /tmp/audio_daemon.sock -j "{\"fileList\":[{\"path\":\"/data/sounds/test.ogg\"}],\"audioType\":3,\"volume\":100}"'
```

| Field | Meaning |
|---|---|
| `fileList` | files, played one after another; the boot script passes two |
| `audioType` | the firmware scripts use 3; other values unknown |
| `volume` | **always set it: without it the file plays silently** |
| `priority` | optional, default 2; up to three sounds are mixed *(from code)* |

## Measuring playback

`/proc/asound/card0/pcm0p/sub0/status` shows `RUNNING` even during silent playback and proves nothing.
Record the microphone device instead while the sound plays (4 channels):

```sh
ssh deebot 'arecord -q -D hw:0,1 -f S16_LE -r 16000 -c 4 -d 3 -t raw -' > rec.raw
```

Channel 2 carries the speaker signal: RMS below 100 when silent, about 2000 for a prompt of normal
loudness. Channels 3 and 4 are the microphone. Skip the first 0.5 s, they contain a click.
