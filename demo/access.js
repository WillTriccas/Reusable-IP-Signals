const fs = require("node:fs");
const request = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify({ allowed: request.active === true }));
