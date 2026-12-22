#!/usr/bin/env python3
"""Builds each product's running release notes page, <product>/release-notes/index.html.

The pages are made from the per-release HTML notes each app's repo already keeps
("<version> (<build>).html"), newest first, with the date of each release's git tag. The
"Also new in …" recaps that patch notes carry are dropped, since every release has its own
entry here. The newest release gets today's date if it isn't tagged yet.

    scripts/build-release-notes.py              # all products
    scripts/build-release-notes.py the-splitter # one

The app repos are expected beside this one (~/Developer/AudioExcavator and so on). Run it
after adding a release's notes, and commit the page with the appcast.
"""

import html
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DEVELOPER = HERE.parent

PRODUCTS = {
    "the-splitter": {
        "name": "The Splitter",
        "repo": DEVELOPER / "AudioExcavator",
        "notes": "Notes/ReleaseNotes",
        "requires": "Requires Apple Silicon and macOS 26.5 or later.",
        "page": "https://trendywestend.com/the-splitter/",
        # Releases from before the per-release files, taken from the old running changelog.
        "legacy": {"file": "changelog.html", "versions": ["0.6", "0.7"]},
        # The tag was made after the release went out (the GitHub release's date).
        "dates": {"0.7": "2026-10-02"},
        "skip": [],
    },
    "symphonia": {
        "name": "Symphonia",
        "repo": DEVELOPER / "MusicBox",
        "notes": "App/Notes/ReleaseNotes",
        "requires": "Requires Apple Silicon and macOS 26 or later.",
        "page": "https://trendywestend.com/symphonia/",
        "legacy": None,
        "dates": {},
        "skip": [],
    },
    "cinematext": {
        "name": "Cinema Text",
        "repo": DEVELOPER / "CinemaText",
        "notes": "CinemaText/Notes/ReleaseNotes",
        "requires": "Requires Apple Silicon and macOS 26.5 or later.",
        "page": "https://trendywestend.com/cinema-text/",
        "legacy": None,
        "dates": {},
        # A build that only tested updating from the one before ("No changes").
        "skip": [("1.2", "21")],
    },
}

RELEASE_FILE = re.compile(r"^(?P<version>\d+(?:\.\d+)*) \((?P<build>\d+)\)\.html$")
RECAP = re.compile(
    r"<(?:h3|p)>\s*(?:<b>)?\s*Also new (?:in|since)[^<]*(?:</b>)?\s*</(?:h3|p)>\s*<ul>.*?</ul>",
    re.S | re.I,
)
VERSION_HEADING = re.compile(r"<h3>\s*Version [^<]*Change Log:?\s*</h3>", re.I)
REQUIRES = re.compile(r"\s*Requires Apple Silicon and macOS [\d.]+ or later\.", re.I)
EMPTY_PARAGRAPH = re.compile(r"<p>\s*</p>")


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def tag_dates(repo):
    """Each tag's date, by its version and build ("v1.2.6-18" → ("1.2.6", "18"))."""
    out = subprocess.run(
        ["git", "-C", str(repo), "tag", "--format=%(refname:short) %(creatordate:short)"],
        capture_output=True, text=True, check=True,
    ).stdout
    dates = {}
    for line in out.splitlines():
        tag, _, day = line.partition(" ")
        match = re.fullmatch(r"v(\d+(?:\.\d+)*)-(\d+)", tag)
        if match:
            dates[(match.group(1), match.group(2))] = day
    return dates


def clean(fragment):
    """A release's notes, ready for the page: no recaps, heading or requirements line."""
    fragment = RECAP.sub("", fragment)
    fragment = VERSION_HEADING.sub("", fragment)
    fragment = REQUIRES.sub("", fragment)
    fragment = EMPTY_PARAGRAPH.sub("", fragment)
    lines = [line.strip() for line in fragment.splitlines()]
    return "\n".join(line for line in lines if line)


def legacy_releases(product):
    """Releases found only in the old running changelog, by their "Version …" headings."""
    legacy = product["legacy"]
    if not legacy:
        return []
    text = (product["repo"] / product["notes"] / legacy["file"]).read_text()
    releases = []
    for version in legacy["versions"]:
        match = re.search(
            r"<h3>\s*Version " + re.escape(version) + r" Change Log:?\s*</h3>(.*?)(?=<h3>|\Z)",
            text, re.S,
        )
        if not match:
            sys.exit(f"{product['name']}: {version} isn't in {legacy['file']}")
        releases.append({"version": version, "build": None, "body": clean(match.group(1))})
    return releases


def releases(product):
    folder = product["repo"] / product["notes"]
    dates = tag_dates(product["repo"])
    found = legacy_releases(product)
    for path in folder.iterdir():
        match = RELEASE_FILE.match(path.name)
        if not match:
            continue
        version, build = match.group("version"), match.group("build")
        if (version, build) in product["skip"]:
            continue
        found.append({"version": version, "build": build, "body": clean(path.read_text())})
    for release in found:
        release["date"] = product["dates"].get(release["version"]) or dates.get(
            (release["version"], release["build"])
        )
        if not release["body"]:
            sys.exit(f"{product['name']} {release['version']}: no notes left after cleaning")
    found.sort(key=lambda r: (version_key(r["version"]), int(r["build"] or 0)), reverse=True)
    # A release is tagged after its page is built, so the newest may have no tag yet.
    if found and not found[0]["date"]:
        found[0]["date"] = date.today().isoformat()
    return found


def nice_date(day):
    if not day:
        return ""
    d = date.fromisoformat(day)
    return f"{d:%B} {d.day}, {d.year}"


def entry(release):
    version = release["version"]
    when = nice_date(release["date"])
    meta = " · ".join(part for part in [
        f'<time datetime="{release["date"]}">{when}</time>' if when else "",
        f"build {release['build']}" if release["build"] else "",
    ] if part)
    return f"""    <section class="release" id="{version}">
      <h3><a href="#{version}">Version {version}</a></h3>
      <p class="meta">{meta}</p>
      <div class="notes">
{indent(release["body"], 8)}
      </div>
    </section>"""


def indent(text, spaces):
    pad = " " * spaces
    return "\n".join(pad + line for line in text.splitlines())


def page(slug, product):
    found = releases(product)
    current = [r for r in found if version_key(r["version"]) >= (1,)]
    betas = [r for r in found if version_key(r["version"]) < (1,)]
    name = html.escape(product["name"])
    jump = " ".join(f'<a href="#{r["version"]}">{r["version"]}</a>' for r in found)
    sections = "\n".join(entry(r) for r in current)
    if betas:
        sections += "\n    <h2 class=\"group\">Earlier betas</h2>\n" + "\n".join(entry(r) for r in betas)
    return f"""<!doctype html>
<!--
  Built by scripts/build-release-notes.py from {product["repo"].name}/{product["notes"]}.
  Don't edit by hand: change the notes there and run the script again.
-->
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{name} Release Notes</title>
  <meta name="description" content="What's new in each version of {name}.">
  <style>
    :root {{
      --bg: #ffffff;
      --text: #1d1d1f;
      --muted: #6e6e73;
      --link: #0066cc;
      --rule: #d2d2d7;
      --chip: #f5f5f7;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #1d1d1f;
        --text: #f5f5f7;
        --muted: #a1a1a6;
        --link: #4da3ff;
        --rule: #424245;
        --chip: #2c2c2e;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 17px/1.55 -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif;
      -webkit-text-size-adjust: 100%;
    }}
    main {{ max-width: 46rem; margin: 0 auto; padding: 3rem 20px 4rem; }}
    header {{ margin-bottom: 2rem; }}
    h1 {{ font-size: 2.2rem; line-height: 1.15; margin: 0 0 0.4rem; letter-spacing: -0.01em; }}
    .requires, .meta {{ color: var(--muted); margin: 0; }}
    .links {{ margin: 0.75rem 0 0; }}
    .links a + a {{ margin-left: 1.25rem; }}
    a {{ color: var(--link); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    nav {{ display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 1.5rem 0 0; }}
    nav a {{
      font-size: 0.85rem; padding: 0.15rem 0.6rem; border-radius: 999px;
      background: var(--chip); color: var(--text);
    }}
    nav a:hover {{ text-decoration: none; color: var(--link); }}
    .release {{ border-top: 1px solid var(--rule); padding: 1.75rem 0 0.5rem; scroll-margin-top: 1rem; }}
    .release h3 {{ font-size: 1.4rem; margin: 0; }}
    .release h3 a {{ color: var(--text); }}
    .release .meta {{ font-size: 0.95rem; margin-top: 0.15rem; }}
    .notes p {{ margin: 0.9rem 0 0.5rem; }}
    .notes ul {{ margin: 0.75rem 0 0; padding-left: 1.25rem; }}
    .notes li {{ margin: 0 0 0.7rem; }}
    .notes code {{ font: 0.9em ui-monospace, Menlo, monospace; }}
    h2.group {{
      font-size: 1rem; text-transform: uppercase; letter-spacing: 0.06em;
      color: var(--muted); margin: 3rem 0 0; padding-bottom: 0.5rem;
    }}
    footer {{ border-top: 1px solid var(--rule); margin-top: 2rem; padding-top: 1.25rem; color: var(--muted); }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>{name} Release Notes</h1>
      <p class="requires">{html.escape(product["requires"])}</p>
      <p class="links"><a href="{product["page"]}">About {name}</a><a href="../download/">Download the latest version</a></p>
      <nav aria-label="Versions">{jump}</nav>
    </header>
{sections}
    <footer><a href="{product["page"]}">Back to {name}</a></footer>
  </main>
</body>
</html>
"""


def main(args):
    slugs = args or list(PRODUCTS)
    for slug in slugs:
        if slug not in PRODUCTS:
            sys.exit(f"Unknown product {slug!r}; one of: {', '.join(PRODUCTS)}")
        out = HERE / slug / "release-notes" / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page(slug, PRODUCTS[slug]))
        print(f"{out.relative_to(HERE)}: {len(releases(PRODUCTS[slug]))} releases")


if __name__ == "__main__":
    main(sys.argv[1:])
