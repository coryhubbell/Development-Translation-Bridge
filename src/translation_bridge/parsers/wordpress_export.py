"""Read the shared parts of a WordPress WXR export."""

import re
from xml.etree import ElementTree


ENCODED_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def read_wxr(path, member):
    return read_wxr_channel(path, member).findall("item")


def read_wxr_channel(path, member):
    return parse_wxr_channel(path.read_bytes(), member)


def parse_wxr_channel(xml: bytes, member):
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", xml.replace(b"\0", b""), flags=re.I):
        raise ValueError("WordPress exports must not contain XML entity declarations")
    root = ElementTree.fromstring(xml)
    if root.tag != "rss" or root.find("channel/{*}wxr_version") is None:
        raise ValueError(f"Expected a WordPress WXR export in {member}")
    return root.find("channel")


def post_meta(item):
    return {
        meta.findtext("{*}meta_key", ""): meta.findtext("{*}meta_value", "")
        for meta in item.findall("{*}postmeta")
    }


def attachment_urls(items):
    return {
        item.findtext("{*}post_id", ""): {
            "url": item.findtext("{*}attachment_url", ""),
            "alt": post_meta(item).get("_wp_attachment_image_alt", ""),
        }
        for item in items if item.findtext("{*}post_type") == "attachment"
        and item.findtext("{*}attachment_url")
    }
