# Gmail Workflow

Use search_gmail first with focused sender, subject,
date, label or Gmail query filters. For relative dates call current_datetime.
Search returns metadata and a next_page_token. Continue with the same filters
and token if more results are required. Read only shortlisted messages with
read_gmail when their contents are needed. Never infer body contents from a
subject. Report incomplete searches and missing information.
