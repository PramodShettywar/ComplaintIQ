# Knowledge base

Each document has YAML front matter. The retriever only uses documents with `status: approved`.

- `authority: RBI` documents summarise a public RBI source. `verification` says how the content was checked:
  - `official_text`: read on the official RBI page.
  - `search_extract`: taken from search-engine extracts of the official page; confirm before relying on it.
- `authority: INTERNAL_SYNTHETIC` documents are made-up SOPs for this demo. They are not any bank's real policy.
- `effective_from` / `effective_to` let the retriever prefer the rule in force on a given date.
