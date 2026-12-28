RENDER DEPLOYMENT

1. Upload the contents of this folder to a GitHub repository (the files should be at the repository root).
2. In Render, choose New + -> Blueprint, then connect that GitHub repository.
3. Render will detect render.yaml. Review the service settings and create/deploy it.
4. Wait for the build and deploy to finish, then open the *.onrender.com URL.

This project is a Python Web Service, not a Static Site. The Render version listens on
0.0.0.0 and uses Render's PORT environment variable.

Notes:
- The included data.js is the initial precomputed dataset. The service can download
  updated historical data and regenerate the scan when its background updater runs.
- Render's free web services can spin down when idle and have ephemeral storage.
  After a restart, generated files and downloaded price data may be recreated.
- Live prices depend on the external ShareSansar page being reachable and parseable.
- A free service may take time to wake up. Keep expectations appropriate for a
  hobby/demo deployment; this is not a guaranteed always-on market data service.
