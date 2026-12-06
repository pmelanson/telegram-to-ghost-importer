#!/usr/bin/python3

import argparse
import html
import json
import time
import zipfile
from pathlib import Path

AUTHOUR_ID = 67
GHOST_IMAGE_DIR = "content/images/tg-import/"

parser = argparse.ArgumentParser(
    prog="gram-to-ghost",
    description=
    "Convert telegram chat export to format readable by Ghost blog universal imports",
    epilog="Yours in solidarity, Moose",
)

parser.add_argument(
    "telegram_export_dir",
    help=
    "ChatExport_date, get this from Desktop Telegram, triple dot menu in a chat",
)
parser.add_argument(
    "--telegram_json",
    default="result.json",
    help="Name of the Telegram JSON export, within telegram_export_dir",
)

parser.add_argument(
    "-o",
    "--output",
    default="gram-to-ghost-import.zip",
    help="Where to write output zip file of post JSON and images.",
)
parser.add_argument(
    "--ghost-version",
    default="6.67.0",
    help="Ghost version this is valid for, to be written in metadata",
)

parser.add_argument(
    "-v",
    "--verbose",
    action=argparse.BooleanOptionalAction,
    help=
    "Whether to tee formatted JSON of Ghost posts to be imported, to stdout.",
)

parser.add_argument(
    "--visibility",
    default="public",
    help="Visibility for all posts. [public|members|paid]",
)
parser.add_argument(
    "--publish",
    action=argparse.BooleanOptionalAction,
    help="Whether to automatically publish all posts.",
)

parser.add_argument(
    "--authour_name",
    required=True,
    help="Plaintext name of authour to be associated with all posts.",
)
parser.add_argument(
    "--authour_slug",
    required=True,
    help="Slug of authour to be associated with all posts.",
)
parser.add_argument(
    "--authour_email",
    help="Email of authour to be associated with all posts.",
)


def _tg_text_to_html(texts: str | list) -> str:
    # Assumes `text` is either a string, or a list of these text object thingies
    # that are either a string or a `{type: 'italic', text: 'pizza'}`
    accumulated_html = "<p>"
    if isinstance(texts, str):
        return f"<p>{html.escape(texts).replace('\n\n', '</p><p>').replace('\n', '<br/>')}</p>"

    for text_part in texts:
        if isinstance(text_part, str):
            accumulated_html += html.escape(text_part)
        else:
            text = html.escape(text_part["text"])
            match text_part["type"]:
                case "link":
                    accumulated_html += f"""<a href="{text}">{text}</a>"""
                case "email":
                    accumulated_html += f"""<a href="mailto:{text}">{text}</a>"""
                case "bold":
                    accumulated_html += f"""<b>{text}</b>"""
                case "italic":
                    accumulated_html += f"""<i>{text}</i>"""
                case "code":
                    accumulated_html += f"""<pre>{text}</pre>"""
                case "pre":
                    accumulated_html += f"""<pre>{text}</pre>"""
                case "mention_name":
                    accumulated_html += f"""@{text}"""
                case "phone":
                    accumulated_html += f"""<a href="tel:{text}">{text}</a>"""
                case "underline":
                    accumulated_html += f"""<u>{text}</u>"""
                case "strikethrough":
                    accumulated_html += f"""<s>{text}</s>"""
                case "blockquote":
                    accumulated_html += f"""<blockquote>{text}</blockquote>"""
                case "spoiler":
                    pass
                case "custom_emoji":
                    pass
                case "plain":
                    accumulated_html += text
                case _:
                    accumulated_html += text

    accumulated_html = accumulated_html.replace("\n\n", "</p><p>")
    accumulated_html = accumulated_html.replace("\n", "<br/>")
    accumulated_html += "</p>"

    return accumulated_html


def _tg_photo(tg_photo_reference: str) -> str:
    # "photos/photoname" -> "content/images/tg-import/photoname"
    return tg_photo_reference.replace("photos/", GHOST_IMAGE_DIR, 1)


def _message_to_post(tg_message: dict) -> dict:
    return {
        "id":
        tg_message["id"],
        "title":
        f"Post {tg_message['id']}",
        "slug":
        f"tg-{tg_message['id']}",
        "html":
        _tg_text_to_html(tg_message["text"]),
        "feature_image":
        _tg_photo(tg_message["photo"]) if "photo" in tg_message else None,
        "type":
        "post",
        "status":
        "draft",
        "created_at":
        tg_message["date"],
        "edited":
        tg_message.get("edited", None),
    }


def main() -> int:
    # TODO: write Contributing.md
    args = parser.parse_args()

    tg_json_path = Path(args.telegram_export_dir) / args.telegram_json

    with tg_json_path.open('r') as f:
        tg_data = json.load(f)

    ghost_posts: list[dict] = []
    last_group_photo: str | None = None

    def _accumulate_posts(tg_message: dict):
        nonlocal ghost_posts, last_group_photo
        # Adds another post to the end of `ghost_posts`, or modifies the last post
        if (tg_message["type"] == "service"
                and tg_message["action"] == "edit_group_photo"):
            last_group_photo = tg_message["photo"]
        elif (tg_message["type"] == "message" and tg_message["text"] == ""
              and "photo" in tg_message and
              len(ghost_posts) > 0  # Only accumulate to last post if it exists
              ):
            # Is this a photo-only message? Roll it into the last post
            ghost_posts[-1]["html"] = (
                f"""<img src="{_tg_photo(tg_message['photo'])}" />""" +
                ghost_posts[-1]['html'])
        elif tg_message["type"] == "message":
            ghost_posts.append(_message_to_post(tg_message))

    for tg_message in tg_data["messages"]:
        _accumulate_posts(tg_message)

    for ghost_post in ghost_posts:
        ghost_post["visibility"] = args.visibility

    ghost_export = {
        "meta": {
            "exported_on": time.time(),
            "version": args.ghost_version
        },
        "data": {
            "posts": [],
            "users": [{
                "id":
                AUTHOUR_ID,
                "name":
                args.authour_name,
                "slug":
                args.authour_slug,
                "email":
                args.authour_email,
                "profile_image":
                _tg_photo(last_group_photo) if last_group_photo else None,
                "roles": ["Author"],
            }],
            "posts_authors": [],  # To be filled in with post_ids
        }
    }

    for post in ghost_posts:
        post["visibility"] = args.visibility

    ghost_export["data"]["posts"] = ghost_posts
    ghost_export["data"]["posts_authors"] = [{
        "post_id": p["id"],
        "author_id": AUTHOUR_ID
    } for p in ghost_posts]

    if args.verbose:
        print(json.dumps(ghost_export, indent=2))

    tg_photos_path = Path(args.telegram_export_dir) / "photos"
    assert (tg_photos_path.is_dir())

    # Add JSON and all photos to a ZIP for import to Ghost
    with zipfile.ZipFile(args.output, "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("posts.json", json.dumps(ghost_export))
        zf.mkdir(GHOST_IMAGE_DIR)
        for tg_photo in tg_photos_path.iterdir():
            zf.write(tg_photos_path / tg_photo.name,
                     arcname=Path(GHOST_IMAGE_DIR) / tg_photo.name)

    return 0


if __name__ == "__main__":
    main()
