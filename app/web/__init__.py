"""The review screen and its API (FR-01, FR-05, FR-12, FR-20, FR-22, FR-23, FR-24, FR-33, FR-34).

`server.create_app` builds the FastAPI app: the routes, and the single page (`page.html`) that renders what they
return. `view` puts together what the screen shows, `edits` turns the owner's texts into a draft and a list of edits,
`export` writes the HubSpot-ready export, and `folders` keeps the week's files under the data folder.
"""
