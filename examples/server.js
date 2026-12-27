// A small service in Node, without any packages. Run it, then check it:
//   node examples/server.js
//   nyota http://localhost:5000/ussd
const http = require("http");

const clinics = {1: ["Kisumu", "Open 8 to 5, Oginga Odinga Street."], 2: ["Nakuru", "Open 9 to 4, Kenyatta Avenue."]};
const list = Object.entries(clinics).map(([key, [town]]) => `${key}. ${town}`).join("\n");
const screens = {
  home: "Clinic finder\n1. Find a clinic\n2. Book a visit\n0. Exit",
  find: `Choose a town\n${list}\n0. Back`,
  book: "Enter the date (DD/MM/YYYY)\n0. Back",
};
const isDate = text => {
  const [, d, m, y] = /^(\d\d)\/(\d\d)\/(\d{4})$/.exec(text) || [];
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCDate() === +d && date.getUTCMonth() === m - 1;
};

function reply(text) {
  let at = "home", note = "";
  // Walk through all answers so far. Refused ones change nothing, which is
  // what keeps the service usable after a typo.
  for (const answer of text ? text.split("*") : []) {
    note = "";
    if (answer === "0") {
      if (at === "home") return "END Goodbye.";
      at = "home";
    } else if (at === "home" && answer === "1") at = "find";
    else if (at === "home" && answer === "2") at = "book";
    else if (at === "find" && clinics[answer]) return "END " + clinics[answer][1];
    else if (at === "book" && isDate(answer)) return `END You are booked for ${answer}.`;
    else note = "Sorry, please try again.\n";
  }
  return "CON " + note + screens[at];
}

http.createServer((request, response) => {
  let body = "";
  request.on("data", part => body += part);
  request.on("end", () => {
    response.setHeader("Content-Type", "text/plain; charset=utf-8");
    response.end(reply(new URLSearchParams(body).get("text") || ""));
  });
}).listen(process.env.PORT || 5000);
