"use strict";
const $ = (q) => document.querySelector(q);
const form = $("form"), dialog = $("dialog");
let redeem = false;
function openMode(mode) {
  redeem = mode === "redeem";
  form.reset();
  $("#error").textContent = "";
  $("#title").textContent = redeem ? "Create your profile" : "Welcome back";
  $("#note").textContent = redeem
    ? "Use the username and one-time code from your private invitation. Save your passphrase for future visits."
    : "Enter your username and password to open the research workspace.";
  for (const field of ["name", "code"]) {
    $("#" + field + "-field").hidden = !redeem;
    form.elements[field].disabled = !redeem;
  }
  $("#pass-title").textContent = redeem ? "Create a password · at least 15 characters" : "Password";
  form.elements.password.type = "password";
  form.elements.password.autocomplete = redeem ? "new-password" : "current-password";
  $("#submit").textContent = redeem ? "Create profile" : "Sign in";
  $(".switch").textContent = redeem ? "Already registered? Sign in" : "Have an invite? Create a profile";
  if (!dialog.open) dialog.showModal();
  form.elements.username.focus();
}
document.querySelectorAll("[data-mode]").forEach((b) => b.onclick = () => openMode(b.dataset.mode));
$(".switch").onclick = () => openMode(redeem ? "login" : "redeem");
$(".close").onclick = () => dialog.close();
dialog.onclose = () => form.reset();
$("#show").onchange = () => form.elements.password.type = $("#show").checked ? "text" : "password";
form.onsubmit = async (event) => {
  event.preventDefault();
  if ($("#submit").disabled) return;
  const action = redeem ? "redeem" : "login";
  const data = Object.fromEntries(new FormData(form));
  $("#error").textContent = "";
  $("#submit").disabled = $(".switch").disabled = true;
  $("#submit").textContent = redeem ? "Creating profile…" : "Signing in…";
  try {
    const result = await fetch("/api/" + action, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data)
    });
    if (result.ok && (await result.json()).ok) {
      form.reset();
      location.replace("/workspace");
      return;
    }
    if (result.status !== 401) throw new Error();
    $("#error").textContent = redeem
      ? "Check the username and code. If you already used this invitation, sign in instead."
      : "Check your username and password, or wait a minute before trying again.";
  } catch {
    $("#error").textContent = "Unable to reach the workspace. Please try again shortly.";
  } finally {
    $("#submit").disabled = $(".switch").disabled = false;
    $("#submit").textContent = redeem ? "Create profile" : "Sign in";
  }
};

// Two strands share the same positions along the axis, like the paired study checks.
const canvas = $("canvas"), ctx = canvas.getContext("2d");
function draw() {
  const w = canvas.clientWidth, h = canvas.clientHeight, scale = Math.min(devicePixelRatio, 2);
  canvas.width = w * scale;
  canvas.height = h * scale;
  ctx.scale(scale, scale);
  ctx.fillStyle = "rgba(176,245,232,.12)";
  for (let x=12; x<w; x+=22) for (let y=12; y<h; y+=22) ctx.fillRect(x,y,1.2,1.2);
  ctx.translate(w*.5, h*.49);
  ctx.rotate(-Math.atan(h/w));
  const span = Math.hypot(w,h), radius = Math.min(w,h)*.205;
  const point = (i, sign) => {
    const a = i*.031+.24;
    return [span*i/425, Math.sin(a)*radius*sign, Math.cos(a)*sign];
  };
  for (let i=-240; i<=240; i+=6) {
    const [x,y,z]=point(i,1);
    ctx.beginPath();
    ctx.moveTo(x,y);ctx.lineTo(x,-y);
    ctx.lineWidth=1.4;ctx.strokeStyle=`rgba(111,232,216,${.14+.22*Math.abs(z)})`;ctx.stroke();
  }
  for(const depth of [-1,1]) for(const side of [-1,1]) {
    const color=side===1?"156,255,204":"82,216,231";
    for(let i=-240;i<=240;i++) {
      const [x,y,z]=point(i,side);
      if(Math.sign(z)!==depth) continue;
      const size=2.1+z*.89;
      for(let j=-7;j<=7;j++) {
        const v=1-Math.abs(j)/9;
        ctx.beginPath();
        ctx.arc(x,y+j*(2.7+z*.75),Math.max(.35,size*v*.86),0,Math.PI*2);
        ctx.fillStyle=`rgba(${color},${v*(.67+z*.31)})`;
        ctx.fill();
      }
      if(i%6===0){
        ctx.beginPath();ctx.arc(x,y,size*1.9,0,Math.PI*2);
        ctx.fillStyle=`rgba(${color},.95)`;ctx.fill();
      }
    }
  }
}
new ResizeObserver(draw).observe(canvas);
