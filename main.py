#!/usr/bin/python3

import argparse
import html
import json
import textwrap
import time
import typing
import zipfile
from enum import Enum
from pathlib import Path

AUTHOUR_ID = 67
TAG_ID = 69
GHOST_IMAGE_DIR = Path("content/images/tg-import/")
GHOST_MEDIA_DIR = Path("content/media/tg-import/")

parser = argparse.ArgumentParser(
    prog="gram-to-ghost",
    description=
    "Convert telegram chat export to format readable by Ghost blog universal imports",
    epilog="Yours in solidarity, Moose",
    formatter_class=argparse.ArgumentDefaultsHelpFormatter,
)

parser.add_argument(
    "telegram_export_dir",
    help=
    "ChatExport_date, get this from Desktop Telegram, triple dot menu in a chat",
)
parser.add_argument(
    "authour_email",
    help="Email of authour to be associated with all posts.",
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
    "--dryrun",
    action=argparse.BooleanOptionalAction,
    help=
    "Whether to exit before writing zipfile and just print a JSON to stdout.",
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
    "--tag",
    help="Tag to apply to all posts.",
)
parser.add_argument(
    "--tag-slug",
    help="Slug of tag to apply to all posts.",
)

parser.add_argument(
    "--authour-name",
    help=
    "Plaintext name of authour to be associated with all posts. Defaults to telegram channel name.",
)
parser.add_argument(
    "--authour-slug",
    help=
    "Slug of authour to be associated with all posts. Defaults to lowercase telegram channel name.",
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


class GhostPost:

    class MediaType(Enum):
        IMAGE = 1
        MEDIA = 2  # i.e. video
        FILE = 3  # i.e. something else
        THUMBNAIL = 4  # Appropriate for a banner, but not embedded in the post

    # Shared among all GhostPosts
    REFERENCED_IMAGES: typing.ClassVar[set[str]] = set()
    REFERENCED_MEDIA: typing.ClassVar[set[str]] = set()
    REFERENCED_FILES: typing.ClassVar[set[str]] = set()

    def __init__(self, tg_message: dict, visibility: str, publish: bool):
        self._post_repr = {
            "id": tg_message["id"],
            "title": f"Post {tg_message['id']}",
            "slug": f"tg-{tg_message['id']}",
            "html": _tg_text_to_html(tg_message["text"]),
            "type": "post",
            "status": "published" if publish else "draft",
            "created_at": tg_message["date"],
            "visibility": visibility,
        }

        if "reply_to_message_id" in tg_message:
            self._post_repr["html"] = (
                f"""[in reply to Post {tg_message["reply_to_message_id"]}""" +
                self._post_repr["html"])
        if "edited" in tg_message:
            self._post_repr["edited"] = tg_message["edited"]
        if "photo" in tg_message:
            self.add_media(tg_message["photo"])
        if "file" in tg_message and "thumbnail" in tg_message:
            self.add_media(tg_message["file"],
                           thumbnail=tg_message["thumbnail"],
                           width=tg_message["width"],
                           height=tg_message["height"])
        elif "file" in tg_message:
            self.add_media(tg_message["file"])
        elif "thumbnail" in tg_message:
            self.add_media(tg_message["thumbnail"], tg_message["thumbnail"])

    def id(self) -> int:
        return self._post_repr["id"]

    def as_post(self) -> dict:
        return self._post_repr

    def add_media(self,
                  tg_media: str,
                  thumbnail: str | None = None,
                  width: int | None = None,
                  height: int | None = None):
        # If passing in a thumbnail, set tg_media = thumbnail
        if tg_media == thumbnail:
            # Trying to add just a thumbnail.
            self._try_add_banner(
                _tg_to_ghost_media(
                    tg_media,
                    GhostPost._register_tg_media(tg_media, is_thumbnail=True)))
            return

        media_type = GhostPost._register_tg_media(tg_media, is_thumbnail=False)
        media_path = _tg_to_ghost_media(tg_media, media_type)
        match media_type:
            case GhostPost.MediaType.IMAGE:
                self._try_add_banner(media_path)
                self._post_repr["html"] = (f"""<img src="{media_path}" />""" +
                                           self._post_repr["html"])
            case GhostPost.MediaType.MEDIA:
                assert thumbnail is not None
                assert width is not None
                assert height is not None
                thumb_path = _tg_to_ghost_media(
                    thumbnail,
                    GhostPost._register_tg_media(thumbnail, is_thumbnail=True))
                self._try_add_banner(thumb_path)
                self._post_repr["html"] = (textwrap.dedent(f"""\
                    <figure class="kg-card kg-video-card kg-width-regular" data-kg-thumbnail="{thumb_path}">
                      <div class="kg-video-container">
                        <video src="{media_path}" width="{width}" height="{height}"
                            playsinline preload="metadata"></video>
                      </div>
                    </figure>
                """) + self._post_repr["html"])
            case GhostPost.MediaType.FILE:
                # I haven't run into examples of this yet, so I don't know what the best thing to do here would be
                pass
            case GhostPost.MediaType.THUMBNAIL:
                raise ValueError(
                    "I should have dealt with this thumbnail at the top of this function!"
                )

    def _try_add_banner(self, image: Path):
        """Returns whether the banner for this post was added."""
        if "feature_image" not in self._post_repr:
            self._post_repr["feature_image"] = str(image)

    @staticmethod
    def _register_tg_media(tg_file: str,
                           is_thumbnail) -> 'GhostPost.MediaType':
        # Register and passthrough a telegram photo or media. Any files that go
        # through here, we'll upload later at zipfile time.
        if is_thumbnail:
            GhostPost.REFERENCED_IMAGES.add(tg_file)
            return GhostPost.MediaType.THUMBNAIL
        if (tg_file.startswith("photos/") or
            (tg_file.startswith("files/") and tg_file.endswith(".jpg"))):
            GhostPost.REFERENCED_IMAGES.add(tg_file)
            return GhostPost.MediaType.IMAGE
        elif (tg_file.startswith("video_files/")):
            GhostPost.REFERENCED_MEDIA.add(tg_file)
            return GhostPost.MediaType.MEDIA
        else:
            GhostPost.REFERENCED_FILES.add(tg_file)
            return GhostPost.MediaType.FILE


def _tg_to_ghost_media(media: str, media_type: GhostPost.MediaType) -> Path:
    basename = Path(media).name
    match media_type:
        case GhostPost.MediaType.IMAGE:
            return GHOST_IMAGE_DIR / basename
        case GhostPost.MediaType.MEDIA:
            return GHOST_MEDIA_DIR / basename
        case GhostPost.MediaType.FILE:
            raise NotImplementedError()
        case GhostPost.MediaType.THUMBNAIL:
            return GHOST_IMAGE_DIR / basename


def main() -> int:
    # TODO: write Contributing.md
    args = parser.parse_args()

    tg_export_dir = Path(args.telegram_export_dir)
    tg_json_path = tg_export_dir / args.telegram_json

    with tg_json_path.open('r') as f:
        tg_data = json.load(f)

    ghost_posts: list[GhostPost] = []
    last_group_photo: str | None = None
    last_channel_name: str | None = None

    for tg_message in tg_data["messages"]:
        # Adds another post to the end of `ghost_posts`, or modifies the last post
        if (tg_message["type"] == "service"
                and tg_message["action"] == "edit_group_photo"):
            last_group_photo = tg_message["photo"]
        elif (tg_message["type"] == "service"
              and (tg_message["action"] == "edit_group_title"
                   or tg_message["action"] == "create_channel")):
            last_channel_name = tg_message["title"]
        elif (tg_message["type"] == "message" and tg_message["text"] == "" and
              len(ghost_posts) > 0  # Only accumulate to last post if it exists
              ):
            # Is this a photo-only message? Roll it into the last post
            if "photo" in tg_message:
                ghost_posts[-1].add_media(tg_message["photo"])
            if "file" in tg_message and "thumbnail" in tg_message:
                ghost_posts[-1].add_media(tg_message["file"],
                                          tg_message["thumbnail"],
                                          width=tg_message["width"],
                                          height=tg_message["height"])
            elif "file" in tg_message:
                ghost_posts[-1].add_media(tg_message["file"])
            elif "thumbnail" in tg_message:
                ghost_posts[-1].add_media(tg_message["thumbnail"],
                                          tg_message["thumbnail"])
        elif tg_message["type"] == "message":
            ghost_posts.append(
                GhostPost(tg_message, args.visibility, args.publish))

    if args.authour_name is not None:
        last_channel_name = args.authour_name
    assert last_channel_name is not None, "Couldn't find a channel name? Please set one with --authour_name"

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
                last_channel_name,
                "slug":
                last_channel_name.lower().replace(" ", "-").replace("'", ""),
                "email":
                args.authour_email,
                "roles": ["Author"],
            }],
            "posts_authors": [],  # To be filled in with post_ids
            "posts_tags": [],  # To be filled in with post_ids
        }
    }

    if last_group_photo:
        GhostPost.REFERENCED_IMAGES.add(last_group_photo)
        ghost_export["data"]["users"][0]["profile_image"] = str(
            _tg_to_ghost_media(last_group_photo, GhostPost.MediaType.IMAGE))

    ghost_export["data"]["posts"] = [
        ghost_post.as_post() for ghost_post in ghost_posts
    ]
    ghost_export["data"]["posts_authors"] = [{
        "post_id": p.id(),
        "author_id": AUTHOUR_ID,
    } for p in ghost_posts]

    if args.tag and args.tag_slug:
        ghost_export["data"]["tags"] = [{
            "id": TAG_ID,
            "name": args.tag,
            "slug": args.tag_slug,
        }]
        ghost_export["data"]["posts_tags"] = [{
            "post_id": p.id(),
            "tag_id": TAG_ID,
        } for p in ghost_posts]

    for file in GhostPost.REFERENCED_FILES:
        print(
            f"Didn't know what to do with {file} sorry boss, you might want to upload that manually"
        )

    if args.dryrun:
        print(json.dumps(ghost_export, indent=2))
        return 0

    # Add JSON and all photos to a ZIP for import to Ghost
    with zipfile.ZipFile(args.output, "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("posts.json", json.dumps(ghost_export))
        zf.mkdir(str(GHOST_IMAGE_DIR))
        zf.mkdir(str(GHOST_MEDIA_DIR))
        for image in GhostPost.REFERENCED_IMAGES:
            zf.write(tg_export_dir / image,
                     arcname=_tg_to_ghost_media(image,
                                                GhostPost.MediaType.IMAGE))
        for media in GhostPost.REFERENCED_MEDIA:
            zf.write(tg_export_dir / media,
                     arcname=_tg_to_ghost_media(media,
                                                GhostPost.MediaType.MEDIA))

    print(
        textwrap.dedent(f"""\
            Zipped and exported {len(ghost_export["data"]["posts"])} posts, with
            {len(GhostPost.REFERENCED_IMAGES)} images and
            {len(GhostPost.REFERENCED_MEDIA)} videos!"""))

    return 0


if __name__ == "__main__":
    main()
