# Demo project (offline, mock)

The full pipeline runs with a placeholder image + placeholder voice:

```bash
python matchsticks.py make examples/demo --pack examples/demo/pack.json --mock --draft
```

Output lands in `examples/demo/exports/`: draft MP4, captions.srt, upload.txt.
The mock voice is not real narration — for the real thing, drop in your
own VO.wav or run the `voice` command. The pack format is shared with
A10 (version 1).
