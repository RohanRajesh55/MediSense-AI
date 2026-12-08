// Optional Worker secrets / vars not declared in wrangler.jsonc (set with
// `wrangler secret put PUBMED_API_KEY` and `wrangler secret put PUBMED_EMAIL`).
interface Env {
  /** NCBI E-utilities API key: raises the PubMed limit from 3 to 10 requests/second. */
  PUBMED_API_KEY?: string;
  /** Contact email sent to NCBI with every E-utilities request. */
  PUBMED_EMAIL?: string;
}
