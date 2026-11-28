# Archive

A topic index of selected Usenet posts and mailing-list threads. The build turns
plain-text transcripts into readable pages and indexes their full text with
Pagefind.

## Build and preview

With Python 3.8 or later and Pagefind 1.5 or later on your `PATH`, install the
Python dependency once and build the site:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 build.py
python3 -m http.server --bind 127.0.0.1 --directory dist 8000
```

Open <http://127.0.0.1:8000/>. Serve `dist/` with any static web server. The
build uses the checked-in `styleless.css` from `../nocss`.

## Add a post or thread

Save a UTF-8 transcript as `src/<slug>.txt`, using a lowercase, hyphenated slug.
Run `python3 build.py` and the new file will appear under Uncategorized with a
title based on its filename.

To choose a title and topic or add attribution, put a YAML header at the very
top of the same file. Add the transcript immediately after the second `---`.
Every field is optional. Git tracks the entire file, and the site’s plain-text
link serves the transcript itself.

```yaml
---
title: x86 is an octal machine
topic: Computer architecture
author: Mark Hopkins
origin: alt.lang.asm
source: http://geocities.com/SiliconValley/heights/7052/opcode.txt
---
```

## Import threads

There are a few scripts in `./scripts/` to import threads from different
providers.
