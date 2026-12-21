# Job provider research

**Reviewed:** 2026-12-21

This is an engineering review of provider access and fit for JobPilot's IT and teaching searches. It is not a legal opinion or a substitute for accepting each provider's current terms.

## Providers reviewed

| Provider | Vacancy coverage and search | Access, price, and restrictions | Fit |
| --- | --- | --- | --- |
| Jooble REST API | General vacancy search by keywords and location. Their response includes title, company, location, snippet, employment type, source, result link, and updated time. The API does not document category, experience, or remote-mode fields. | Requires registration and a key for each target country/domain. Current docs state a 100-request/day free limit per country key, reset at UTC midnight; higher limits require contacting Jooble. API terms must be reviewed for JobPilot's public/product usage before enabling the source. | Best first broad-market candidate for both IT and teaching keyword searches, subject to regional key and terms review. No key is configured in this repository. |
| Adzuna | General job-ad search and categories across supported country endpoints. Could search IT and teaching terms, subject to market coverage. | Requires `app_id` and `app_key`. The API terms state a free key is for evaluation. Ongoing use in a product/service that generates revenue or leads requires a licence; displayed adverts have attribution/link requirements. Current account-specific limits and commercial price are not published as a universal tariff. | Potential multi-country option after licensing and current category coverage are confirmed. Not enabled. |
| USAJOBS | U.S. federal vacancy search by keywords, location, job category, remote indicator, schedule, and page. It is a government/federal source only. | Requires a completed API-key request and a registered user-agent email. Current terms describe public job data as open for lawful commercial/noncommercial reuse, while access still requires credentials and rate limits may change. Source, official announcement link, retrieval date, and non-endorsement notice are encouraged. | Strong source for federal U.S. opportunities, not a general U.S. or international job feed. Could include IT and education roles when federal agencies publish them. Not enabled. |
| Remotive | Remote-only jobs; categories and text search are documented. Coverage is concentrated in remote-friendly categories, especially software roles. | Public API data is delayed 24 hours. Their documentation asks publishers to link each job to Remotive and identify Remotive as source, advises at most four fetches/day and says over two requests/minute can be blocked. It also describes a private paid API and prohibits sending their jobs to third-party job sites. | Possible IT-only remote source after confirming JobPilot display is permitted. It is not a broad teaching source and is not enabled. |

## Recommendation

Start with one Jooble country key for a controlled integration test, after reviewing Jooble's current API terms for the intended JobPilot use. Its documented query shape fits keyword/location search, but it does not supply explicit category, experience, or work-mode metadata. The application must not manufacture those values from titles or descriptions. Unsupported filters should return a clear error until a provider supplies those fields.

For broader product use, compare the Jooble account terms with an Adzuna licence. If U.S. federal roles are valuable, evaluate USAJOBS separately because it offers clean official announcement links and broader public-data reuse terms, but only federal roles. Do not aggregate or republish Remotive data until its third-party-site restrictions are clarified for this product.

## Architecture decision

- Provider credentials stay in server environment/secret storage. The API-key-bearing Jooble URL is not logged or returned to clients.
- A provider adapter returns normalized, attributed results. Search is live/on-demand; no third-party listing table is added. The existing `JobApplication` model remains for candidate-owned tracking records.
- A provider must declare supported filters. Category, experience, and work mode are only populated/filtered from explicit provider fields. No inferred qualifications or listing metadata.
- Search errors are mapped to stable API errors, with provider secrets and raw upstream response bodies removed.
- Applications are never submitted to providers. A candidate can use an original source link and separately save a listing into the existing tracker.

## Official sources

- [Jooble REST API docs](https://help.jooble.org/en/support/solutions/articles/60001448238)
- [Jooble API connection/key guide](https://help.jooble.org/en/support/solutions/articles/60000922689-how-to-connect-to-the-jooble-rest-api-after-receiving-the-key)
- [Jooble API registration portal](https://jooble.org/api/about)
- [Adzuna API overview](https://developer.adzuna.com/overview)
- [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service)
- [USAJOBS authentication](https://developer.usajobs.gov/guides/authentication)
- [USAJOBS search API reference](https://developer.usajobs.gov/api-reference/get-api-search)
- [USAJOBS access request and terms](https://developer.usajobs.gov/apirequest/index)
- [Remotive API docs and terms](https://github.com/remotive-com/remote-jobs-api/blob/main/README.md)
