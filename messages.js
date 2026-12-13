// Shows the result of login/register above the form.
const params = new URLSearchParams(location.search);
const messages = {
  missing: "Please fill in all fields.",
  short: "Password must be at least 8 characters.",
  badid: "Faculty ID must follow the format YYYY-NNNNN.",
  taken: "That username or Faculty ID is already registered.",
  invalid: "Wrong username or password.",
};

const text = params.has("registered")
  ? "Account created. You can log in now."
  : messages[params.get("error")];

const form = document.querySelector(".login-form");
if (text && form) {
  const note = document.createElement("p");
  note.setAttribute("role", "alert");
  note.textContent = text;
  form.before(note);
}