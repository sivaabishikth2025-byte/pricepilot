// PricePilot frontend config.
// redirectUri follows whatever host you're on (CloudFront / Amplify / Netlify / custom).
window.PRICEPILOT_CONFIG = {
  apiBaseUrl: "https://iewwspxyp1.execute-api.us-east-1.amazonaws.com",
  hostedUiDomain: "https://pricepilot-120569623789.auth.us-east-1.amazoncognito.com",
  userPoolClientId: "20v44cdrbns60jsbd1ccrnqg4g",
  redirectUri: window.location.origin,
};
