/* 物值 Worthly - 首次注册页 */
"use strict";

const form = document.getElementById("setup-form");
const errBox = document.getElementById("setup-error");
const submitBtn = document.getElementById("setup-submit");

async function checkState() {
  try {
    const resp = await fetch("/api/auth/status");
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.registered) {
      window.location.replace(data.authenticated ? "/" : "/login.html");
    }
  } catch (_) {
    /* 读取失败时留在注册页 */
  }
}

function fail(msg) {
  errBox.textContent = msg;
  errBox.hidden = false;
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  errBox.hidden = true;

  const username = document.getElementById("s-user").value.trim();
  const password = document.getElementById("s-pass").value;
  const confirm = document.getElementById("s-pass2").value;

  if (password.length < 8) {
    fail("密码至少 8 位");
    return;
  }
  if (password !== confirm) {
    fail("两次输入的密码不一致");
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "创建中…";
  try {
    const resp = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (resp.ok) {
      window.location.replace("/");
      return;
    }
    let detail = `创建失败（${resp.status}）`;
    try {
      const data = await resp.json();
      if (data && data.detail) detail = typeof data.detail === "string" ? data.detail : detail;
    } catch (_) {
      /* 忽略解析失败 */
    }
    fail(detail);
  } catch (_) {
    fail("网络异常，请稍后重试。");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "创建账号并进入";
  }
});

checkState();
