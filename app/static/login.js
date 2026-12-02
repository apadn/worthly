/* 物值 Worthly - 登录页 */
"use strict";

const form = document.getElementById("login-form");
const errBox = document.getElementById("login-error");
const submitBtn = document.getElementById("login-submit");

async function checkSession() {
  try {
    const resp = await fetch("/api/auth/status");
    if (!resp.ok) return;
    const data = await resp.json();
    if (!data.registered) {
      window.location.replace("/setup.html");
      return;
    }
    if (data.authenticated) {
      window.location.replace("/");
    }
  } catch (_) {
    /* 未登录时忽略 */
  }
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  errBox.hidden = true;
  submitBtn.disabled = true;
  submitBtn.textContent = "登录中…";
  try {
    const resp = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: document.getElementById("l-user").value.trim(),
        password: document.getElementById("l-pass").value,
      }),
    });
    if (resp.ok) {
      window.location.replace("/");
      return;
    }
    let detail = `登录失败（${resp.status}）`;
    try {
      const data = await resp.json();
      if (data && data.detail) detail = typeof data.detail === "string" ? data.detail : detail;
    } catch (_) {
      /* 忽略解析失败 */
    }
    errBox.textContent = detail;
    errBox.hidden = false;
  } catch (e) {
    errBox.textContent = "网络异常，请稍后重试。";
    errBox.hidden = false;
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "登录";
  }
});

checkSession();
