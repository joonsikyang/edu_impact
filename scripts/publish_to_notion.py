import os
import json
import requests
import frontmatter

NOTION_TOKEN = os.environ["NOTION_TOKEN"]
NOTION_DATABASE_ID = os.environ["NOTION_DATABASE_ID"]
GITHUB_REPO = os.environ.get("GITHUB_REPO", "")
GITHUB_SHA = os.environ.get("GITHUB_SHA", "")
CHANGED_FILES = os.environ.get("CHANGED_FILES", "")

HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": "2022-06-28",
}


def github_raw_url(filepath):
    return f"https://github.com/{GITHUB_REPO}/blob/{GITHUB_SHA}/{filepath}"


def read_file(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read()


def parse_file(filepath):
    """Parse frontmatter + content from md file. For html, just use filename as title."""
    if filepath.endswith(".html"):
        filename = os.path.basename(filepath).replace(".html", "")
        return {"title": filename, "type": "분석", "project": "", "tags": []}, ""

    raw = read_file(filepath)
    post = frontmatter.loads(raw)

    meta = {
        "title": post.get("title") or os.path.basename(filepath).replace(".md", ""),
        "type": post.get("type", "기타"),
        "project": post.get("project", ""),
        "tags": post.get("tags", []),
    }
    return meta, post.content


def md_to_notion_blocks(content):
    """Convert markdown lines to simple Notion paragraph blocks (max 100 blocks)."""
    blocks = []
    for line in content.splitlines()[:100]:
        line = line.strip()
        if not line:
            continue
        blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": line[:2000]}}]
            },
        })
    return blocks


def page_exists(title):
    """Check if a page with the same title already exists in the DB."""
    url = "https://api.notion.com/v1/databases/" + NOTION_DATABASE_ID + "/query"
    payload = {
        "filter": {
            "property": "이름",
            "title": {"equals": title}
        }
    }
    res = requests.post(url, headers=HEADERS, json=payload)
    data = res.json()
    results = data.get("results", [])
    if results:
        return results[0]["id"]
    return None


def create_page(filepath, meta, content):
    title = meta["title"]
    github_url = github_raw_url(filepath)

    properties = {
        "이름": {
            "title": [{"text": {"content": title}}]
        },
        "유형": {
            "select": {"name": meta["type"]} if meta["type"] else None
        },
        "GitHub": {
            "url": github_url
        },
    }

    # Remove None values
    properties = {k: v for k, v in properties.items() if v is not None}

    if meta.get("project"):
        properties["프로젝트"] = {"select": {"name": meta["project"]}}

    if meta.get("tags"):
        properties["태그"] = {
            "multi_select": [{"name": t} for t in meta["tags"]]
        }

    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": properties,
    }

    if content:
        payload["children"] = md_to_notion_blocks(content)

    res = requests.post("https://api.notion.com/v1/pages", headers=HEADERS, json=payload)
    if res.status_code == 200:
        page = res.json()
        print(f"✅ Created: {title} → {page['url']}")
    else:
        print(f"❌ Failed to create {title}: {res.status_code} {res.text}")


def update_page(page_id, filepath, meta, content):
    title = meta["title"]
    github_url = github_raw_url(filepath)

    properties = {
        "GitHub": {"url": github_url},
    }
    if meta.get("type"):
        properties["유형"] = {"select": {"name": meta["type"]}}
    if meta.get("project"):
        properties["프로젝트"] = {"select": {"name": meta["project"]}}
    if meta.get("tags"):
        properties["태그"] = {"multi_select": [{"name": t} for t in meta["tags"]]}

    requests.patch(
        f"https://api.notion.com/v1/pages/{page_id}",
        headers=HEADERS,
        json={"properties": properties},
    )

    if content:
        # Append new content block
        blocks = md_to_notion_blocks(content)
        if blocks:
            requests.patch(
                f"https://api.notion.com/v1/blocks/{page_id}/children",
                headers=HEADERS,
                json={"children": blocks},
            )

    print(f"🔄 Updated: {title}")


def main():
    files = [f.strip() for f in CHANGED_FILES.split(",") if f.strip()]
    for filepath in files:
        if not os.path.exists(filepath):
            print(f"⏭️  Skipped (deleted): {filepath}")
            continue

        print(f"Processing: {filepath}")
        meta, content = parse_file(filepath)
        existing_id = page_exists(meta["title"])

        if existing_id:
            update_page(existing_id, filepath, meta, content)
        else:
            create_page(filepath, meta, content)


if __name__ == "__main__":
    main()
