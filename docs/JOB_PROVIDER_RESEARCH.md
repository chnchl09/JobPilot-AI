# Job provider research

**Reviewed:** 2026-12-21

This is an engineering review of provider access and fit for JobPilot's IT and teaching searches. It is not a legal opinion. Current terms and account-specific access should be confirmed with each provider before product use.

## Active provider decision: Adzuna

Adzuna provides a REST search endpoint for job adverts. The request path includes a country code and page number; `app_id` and `app_key` are required query parameters. The API documents keyword and location search and returns a result count plus results containing an ID, title, description snippet, company, location, redirect URL, optional salary values, contract data, and creation time. JobPilot's adapter targets India (`in`) and preserves those available fields.

Adzuna issues registered API users a free key for evaluation. Its terms allow publishing Adzuna listings subject to attribution: each displayed advert must include the word **Adzuna**, at least 116 × 23 pixels, linked to `http://www.adzuna.co.uk` or the relevant local domain. The UI implements this for India as a visible link to `https://www.adzuna.in/` on each result.

The terms state that commercial, government, or academic API use is subject to a 14-day trial for coverage, quality, and usability validation. Ongoing use in a product or service that generates revenue or leads requires a licence agreement. Therefore, JobPilot must keep listings disabled until the appropriate written licence and use scope are confirmed. Account-specific limits appear in the Adzuna account; the reviewed API terms do not state a universal request quota or public price.

Registration is at [developer.adzuna.com/signup](https://developer.adzuna.com/signup). It requests username, email, password, organisation/group name and website, application type, monthly visitors, primary geographic market, and optionally industry. Credentials must be held server-side as `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. `ADZUNA_LISTINGS_ENABLED` remains `false` unless account access and the applicable licence have been confirmed.

## Other provider findings

| Provider | Vacancy coverage and search | Access and restrictions | Decision |
| --- | --- | --- | --- |
| Jooble REST API | General keyword/location search. | The India request previously returned 403. Jooble is no longer selected by configuration; no further troubleshooting or live requests are planned. | Inactive. The provider-neutral interface and discovery service remain. |
| USAJOBS | U.S. federal vacancies, with government announcement links. | Requires an API-key request and registered user-agent email. Federal source only; current terms and access limits must be reviewed for intended use. | Not enabled. |
| Remotive | Remote-only roles, with software-heavy coverage. | Data is delayed; its terms include attribution and restrictions on third-party job-site distribution. | Not enabled. |

## Architecture and safety decisions

- `JobProvider`, `JobSearchQuery`, `ProviderPage`, and `NormalizedJob` remain provider-neutral contracts.
- The Adzuna adapter uses a fixed India endpoint and server-side `app_id`/`app_key`. It bounds time and response size and maps authentication, rate-limit, and upstream errors without returning credentials or raw response content.
- Adzuna is the only provider built by configuration. Both credentials and the explicit `ADZUNA_LISTINGS_ENABLED=true` licensing gate are required. The example environment keeps the gate false.
- The adapter supports keyword and location. It does not infer category, experience, or work-mode values from titles or snippets; unsupported filters continue to return an explicit error.
- Results are searched on demand and not persisted as provider job entities. Existing candidate-owned application tracking remains account-scoped.
- Automated tests use dummy credentials and mocked HTTP responses. No live Adzuna request is part of tests.
- Public/product listings must remain disabled until the account is approved and the applicable written licence and exact attribution/display rules are confirmed.

## Official sources

- [Adzuna API overview](https://developer.adzuna.com/overview)
- [Adzuna job search endpoint](https://developer.adzuna.com/docs/search)
- [Adzuna API terms of service](https://developer.adzuna.com/docs/terms_of_service)
- [Adzuna API registration](https://developer.adzuna.com/signup)
- [Jooble REST API documentation](https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation)
- [USAJOBS authentication](https://developer.usajobs.gov/guides/authentication)
- [USAJOBS search API reference](https://developer.usajobs.gov/api-reference/get-api-search)
- [Remotive API docs and terms](https://github.com/remotive-com/remote-jobs-api/blob/main/README.md)
