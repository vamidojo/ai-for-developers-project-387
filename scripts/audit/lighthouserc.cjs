const origin = process.env.APP_ORIGIN;

if (!origin) {
  throw new Error("APP_ORIGIN is required");
}

const parsedOrigin = new URL(origin);
if (
  parsedOrigin.protocol !== "https:" ||
  parsedOrigin.origin !== origin ||
  parsedOrigin.pathname !== "/" ||
  parsedOrigin.search ||
  parsedOrigin.hash
) {
  throw new Error("APP_ORIGIN must be a public HTTPS origin");
}

module.exports = {
  ci: {
    collect: {
      url: [new URL("/", origin).href, new URL("/booking", origin).href],
      numberOfRuns: 3,
      settings: {
        preset: "desktop",
        onlyCategories: ["accessibility", "seo"],
        chromeFlags: "--headless=new --no-sandbox",
      },
    },
  },
};