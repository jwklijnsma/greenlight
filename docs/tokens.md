# Tokens and permissions

greenlight reads tokens only from environment variables (`GITHUB_TOKEN`, `GITLAB_TOKEN`, or whatever
`token_env` says). They're used for the API and for `git clone`/`push` over HTTPS, and are
removed from every log line and error message.

## GitHub — fine-grained personal access token

Repository access: the repos you list. Permissions:

| Permission | Access | Why |
|---|---|---|
| Contents | Read and write | clone, push the fix commit |
| Pull requests | Read and write | list PRs, read review comments, post the comment |
| Checks | Read | find failed check runs |
| Actions | Read | download failed job logs |
| Metadata | Read | required |

!!! tip "Why not the Actions `GITHUB_TOKEN`?"
    Pushes made with the Actions token don't start new workflow runs, so the PR would never
    turn green. A push with a PAT triggers CI normally.

## GitLab — project or group access token

Role **Developer** (higher if the branch is protected), scopes `api` and `write_repository`.
