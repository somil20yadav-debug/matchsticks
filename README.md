# Matchsticks 🎬

> **Created & developed by [Somil Yadav](https://github.com/somil20yadav-debug)**
> Script se documentary video, apne computer par — bina paid API ke.

Matchsticks ek local Python video engine hai: script ko scene beats mein
kaatna, image lagana, voiceover, shabd-dar-shabd caption timing, scene ke
mood ke hisaab se BGM/SFX, camera movement, aur final MP4 render — lambi
1080p video bhi, vertical Short bhi, ek hi project se.

Ye ECHOES UNSEALED channel ki videos banane mein asal mein use hota hai
(~7 long masters aur 16+ Short parts bane hain; imaandaar catalog
[CATALOG.md](CATALOG.md) mein hai).

**Sach wali baatein pehle:**
- Motion sirf image + code se hai — camera movement default, do-image
  (pehle/baad) badlaav jahan motion lage. Video clip scene nahi hai.
- Default path local hai. Edge-TTS Microsoft ke server use karta hai;
  pura offline chahiye to Kokoro (local) ya apni `VO.wav` do.
- Image khud daal sakte ho (`img/clean/s01.jpg`, do-image ke liye
  `s01b.jpg`), ya optional providers use karo.

## Shuru karo

```bash
pip install -r requirements.txt
python matchsticks.py doctor        # kya hai, kya missing, fix kya
python matchsticks.py menu          # saare commands ek jagah
```

FFmpeg bhi chahiye (`winget install Gyan.FFmpeg` / `brew install ffmpeg` /
`apt install ffmpeg`). Doctor bata dega.

### Ek command mein video

```bash
python matchsticks.py make nalanda --topic "Nalanda University burning"
python matchsticks.py make nalanda --pack a10-pack.json   # A10 ka pack
python matchsticks.py make examples/demo --pack examples/demo/pack.json --mock --draft
```

`make` poori pipeline chalata hai — story → images → voice → captions →
audio → render → upload pack → report. Beech mein fail ho to dobara chalane
par ho chuke steps skip ho jate hain (resume). `--dry-run` sirf plan dikhata
hai. `--mock` offline demo hai: placeholder image/voice, asli narration nahi.

### Optional local models

Local Whisper caption timing, Kokoro voice, ya GPU image generation chahiye
to:

```bash
pip install -r requirements-local.txt
```

Bina inke bhi chalta hai — apni `VO.wav` do, caption scene timing par
chalega, aur `captions` command saaf bata dega ki pakka sync ke liye
Whisper chahiye.

## Commands

| Command | Kaam |
|---|---|
| `doctor` | setup check, missing cheez + fix |
| `make <slug>` | ek-command poori pipeline, resume ke saath |
| `batch <slug>…` | queue mein ek ke baad ek |
| `story / generate / voice / ingest` | alag-alag step |
| `images <slug>` | image order check, missing pehle bata de |
| `sound <slug>` | scene-mood BGM + SFX + voice ducking → `mix.wav` |
| `captions <slug>` | caption sync report |
| `qc <slug>` | quality check — kaala frame, khaali scene, timing |
| `render <slug> [--preset long\|short] [--draft]` | MP4 render |
| `upload <slug>` | title/description/chapters/SRT pack |
| `report <slug>` | A10 ke liye wapas report file |
| `style <slug> --font … --caption … --camera …` | apna style lock |

## Audio

BGM scene ke mood se banta hai (horror/mystery/triumph/calm/tension),
SFX scene ke shabdon se judta hai (baarish, talwaar, darwaza…), narration
par music khud dab jata hai (ducking), pehle 2 second mein hook sound,
aur final mix YouTube loudness (~-14 LUFS, RMS approx) par normalize hota
hai. `audio_qc.json` mein report milti hai. Saara BGM/SFX code se banta
hai — koi sample nahi, copyright claim wala kuch nahi.

## A10 ke saath

ASHOKA-10 topic/script/thumbnail idea deta hai, Matchsticks video banata
hai. Dono standalone bhi chalte hain. Judne ke liye ek versioned pack
format hai (`matchsticks-pack` v1 — script, scene list, image prompts,
style): `make <slug> --pack pack.json`. Version mismatch par saaf error
aata hai, galat video chup-chaap nahi banta. Render ke baad
`matchsticks_report.json` wapas milta hai jo A10 padh sakta hai.
Example: [examples/demo/pack.json](examples/demo/pack.json).

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — [LICENSE](LICENSE).
