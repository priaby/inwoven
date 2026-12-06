# Where to work

Read before you read or edit product files. Where you work depends on where the product stores them.

## Find the storage option

With a saved Inwoven key, send `GET https://backlog.works/api/v1/products/<id>/files/backlog` with `Authorization: Bearer <key>`.
`<id>` is the product id from the setup answer. Act on the answer:

- 200: Inwoven stores the files. The option is Inwoven only or GitHub and Inwoven. Work through the API.
- 409 `not_hosted`: the option is GitHub only, or Inwoven does not store this file yet. Work in your checkout.
- 401: the key ended. Work in your checkout. A key from a setup approved on the link ends when the product connects a repository.
- No key: work in your checkout.

## Inwoven only

Read and write through the API. Nothing is in a repository.
GET returns the Markdown and an `ETag`. PUT the whole file with `Content-Type: text/markdown` and `If-Match: <ETag>`. `If-Match: 0` creates a missing file.
The API has backlog, goals, impact and wardley. It has no learnings.md.
The API also reads History, the earlier versions of each file. It never restores one.
The Wardley map is in Pro: a Free product answers 403 `plan` to a GET and to a PUT of wardley.

## GitHub and Inwoven

Read and write backlog, goals, impact and wardley through the API, also when you have a checkout. The calls are the same. Edit learnings.md in the checkout: the API does not have it.
People see your change within seconds. Inwoven commits it to the repository within 5 minutes, or once a day when the person set that.
The answer to a PUT has the header `Inwoven-GitHub`: `state` is `waiting`, `retrying` or `sent`.
When `retrying` has a `cause`, every change is still saved to Inwoven and the API still answers: tell the person the header's `next`. With `Retry-After`, the commit goes after those seconds.
The file in your checkout can be older than Inwoven's text: take the text you edit from GET, not from the checkout.
Inwoven also merges a commit you push to these files, but people see it later. Push them only when you have no key.

## GitHub only

Inwoven stores none of the files, and the API answers 409 `not_hosted`.
Work in your checkout: pull, edit, then commit and push when the person or the repo instructions ask.

## Keep a person's text

A person's text wins over yours. Write in this order, every time:

1. GET the file. Keep its text and its `ETag` together.
2. Make your change in that text. Never in a copy you read earlier, and never in the file from your checkout.
3. PUT the whole text with that `ETag`.

A GET only for the `ETag`, then a PUT of an older copy with your edit, still replaces what a person wrote since that copy. The server cannot always see it.

## Read History

Read History when your person asks what changed, or lost text and wants it back.

- `GET .../products/<id>/history/<kind>` lists the versions, newest first: `version`, `at`, `by` and `what`. `?before=<older>` gets the next 50.
- `GET .../products/<id>/history/<kind>/<version>` returns that version's Markdown. It has no `ETag`.

Find the version that holds the lost text. Tell your person its `version`, its time and who made it. Your person restores it in History. You cannot.
Never build a PUT from a version. To change a file, GET the file and make your change in that text.
A Free product answers 403 `plan`: earlier versions are in Pro. Tell your person what `next` says.

## When a write is refused

Nothing is written on a refusal. `next` in the answer says what to do.

- 412 `stale`: someone saved after your read.
- 409 `keeps_newer_text`: your PUT would change text that someone changed after your read, or put back text that someone replaced since your last write.

Both answers have `changes`, a list of `{item, title, field, by, version}`, and `current`. `by.kind` is `person` or `agent`; `by.name` says who. For each entry:

- A person's text: keep it and put your change around it. Tell your person what you wanted to change there. Name the item and the field.
- Another agent's text: keep it, because the first change stays. Ask your person which change to keep.

Then GET again and build the PUT from that text. A version or an `ETag` from a refusal is not a read.

- 403 `plan`: the Wardley map is in Pro and this product is Free. Tell your person what `next` says.
- 409 `not_hosted` on a write: edit the file in your checkout.
- 422: the file breaks the format. `messages` says where. Fix it and PUT again. Nothing was changed.
- A refused push from your checkout: pull. On a clash keep the text a person committed and put your change around it. Tell your person what you wanted to change, with the item and the field. For another agent's commit, keep the first change and ask your person.
