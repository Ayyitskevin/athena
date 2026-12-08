- **A sign-in provider's endpoints must be HTTPS.** Athena posts the client
  secret to the token endpoint and reads the signing keys from the JWKS URI,
  and both come from the provider's discovery document. The issuer was held to
  HTTPS at startup; the endpoints its document names were not. A document that
  names plain HTTP, a local file or any other scheme for the authorization
  endpoint, the token endpoint or the JWKS URI is now refused, as OpenID
  Connect Discovery requires.
