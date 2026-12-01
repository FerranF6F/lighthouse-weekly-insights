"""The Marketing OS's pages and their API (FR-01, FR-05, FR-12, FR-20, FR-22, FR-23, FR-24, FR-27 to FR-30, FR-33,
FR-34).

`server.create_app` builds the FastAPI app with five pages: the email app (`page.html`), My work, the approvals
inbox, Sources and Signals. The server holds the email app's routes; `inbox`, `pages`, `sources`, `work` and `emails`
hold the others, and `view_as` the team a page is viewed as. `view` puts together what the email app shows, `edits`
turns the owner's texts into a draft and a list of edits, `export` writes the HubSpot-ready export, and `folders`
keeps the week's files under the data folder.
"""
