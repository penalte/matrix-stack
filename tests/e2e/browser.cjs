// Real browser sessions against disposable HTTPS origins. Never print codes or session data.
const {chromium} = require("playwright");
const {execFileSync} = require("node:child_process");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const [lab, mode] = process.argv.slice(2);
const host = "https://chat.example.org:18443";
const provider = "01KF5QNHKZBS6DVJN4WQMX68AG";
const exec = (...args) => execFileSync("docker", ["exec", lab, ...args],
    {encoding:"utf8", stdio:["ignore","pipe","pipe"]}).trim();
const click = (p, label) => p.getByText(label, {exact:true}).first().click();
async function local(p) {
    await p.locator("[name=username]").fill("operator");
    await p.locator("[name=password]").fill(exec("cat","/data/secrets/initial-admin-password"));
    await click(p, "Continue");
    await p.waitForURL(/\/auth\/consent\//);
}
async function invitation(p) {
    const password = crypto.randomBytes(24).toString("base64");
    await p.goto(host + "/auth/register");
    await p.locator("[name=username]").fill("invited");
    await p.locator("[name=password]").fill(password);
    await p.locator("[name=password_confirm]").fill(password);
    await p.getByText("This username is available").waitFor();
    await p.locator("[name=password_confirm]").blur();
    await p.getByText("Passwords match!").waitFor();
    await p.locator("form button[type=submit]").click();
    if (await p.locator("[name=token]").waitFor({timeout:3500}).then(() => false, () => true)) {
        if (new URL(p.url()).pathname === "/auth/register") await p.locator("[name=password_confirm]").press("Enter");
    }
    await p.locator("[name=token]").waitFor();
    const invite = crypto.randomBytes(12).toString("hex");
    exec("mas-cli","manage","issue-user-registration-token","--config","/run/matrix-suite/mas.json",
         "--token",invite,"--usage-limit","1");
    await p.locator("[name=token]").fill(invite);
    await click(p,"Continue");
    await click(p,"Skip");
    await p.waitForURL(u => !u.pathname.includes("/register"));
    const denied = await p.evaluate(async password => {
        const response = await fetch("/_matrix/client/v3/login", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({type:"m.login.password", identifier:{type:"m.id.user",user:"invited"},password})
        });
        if (!response.ok) return -1;
        const {access_token} = await response.json();
        return (await fetch("/_synapse/admin/v2/users", {headers:{Authorization:"Bearer " + access_token}})).status;
    }, password);
    assert.equal(denied,403);
    assert(exec("matrixctl","users","list").split(/\s+/).includes("invited"));
}

async function checkSable(context, page) {
    const prompts = [];
    context.on("request", r => {
        const url = new URL(r.url());
        if (url.hostname === "id.example.org" && url.pathname === "/authorize") {
            prompts.push(url.searchParams.get("prompt"));
            assert(url.searchParams.get("redirect_uri").includes(provider));
        }
    });
    async function begin() {
        await page.goto(host);
        await page.getByText("Sign in with a QR code", {exact:true}).waitFor();
        const popup = context.waitForEvent("page");
        await click(page, "Sign in with chat.example.org");
        const q = await popup;
        await Promise.race([q.waitForURL(/\/auth\/consent\//), q.getByText(/Continue with Single sign-on/).waitFor()]);
        if (q.url().includes("/auth/login")) await q.getByText(/Continue with Single sign-on/).click();
        await q.waitForURL(/\/auth\/consent\//);
        await q.getByText("@fixture:chat.example.org",{exact:true}).waitFor();
        return q;
    }
    const first = await begin();
    await Promise.all([first.waitForEvent("close"), click(first,"Cancel")]);
    const retry = await begin();
    assert.deepEqual(prompts, ["login", "login"]);
    await click(retry,"Continue");
    await page.waitForURL(/\/setup/);
    const sessions = () => exec("runuser","-u","postgres","--","psql","-d","mas","-Atc",
        "SELECT b.finished_at IS NULL, o.finished_at IS NULL, u.can_request_admin " +
        "FROM oauth2_sessions o JOIN user_sessions b USING(user_session_id) JOIN users u ON o.user_id=u.user_id " +
        "WHERE username='fixture' ORDER BY o.created_at DESC LIMIT 1");
    assert.equal(sessions(),"t|t|f");
    const logout = JSON.parse(exec("curl", "-fsS", "--cacert", "/lab/ca", "https://id.example.org:18444/logout"));
    const status = await page.evaluate(async ({logout, provider}) => {
        const response = await fetch("/auth/upstream/backchannel-logout/" + provider,
            {method:"POST", body:new URLSearchParams({logout_token:logout})});
        return response.status;
    }, {logout, provider});
    assert([200,204].includes(status));
    assert.equal(sessions(),"f|t|f");
}

(async () => {
    const browser = await chromium.launch({
        channel: process.platform === "win32" ? "msedge" : undefined,
        args:["--host-resolver-rules=MAP chat.example.org:443 127.0.0.1:18443,MAP chat.example.org 127.0.0.1,MAP id.example.org 127.0.0.1",
              "--no-proxy-server"]
    });
    const newContext = async () => {
        const context = await browser.newContext({ignoreHTTPSErrors:true,serviceWorkers:"block",locale:"en-US"});
        context.setDefaultTimeout(45000);
        return context;
    };
    try {
        const c = await newContext();
        const p = await c.newPage();
        if (mode === "disabled") {
            for (const path of ["/admin/","/admin/callback","/admin/config.json"])
                assert.equal((await p.goto(host + path)).status(),404);
        } else if (mode === "sable") {
            await checkSable(c, p);
        } else if (mode === "admin") {
            const response = await p.goto(host + "/admin/");
            assert((await response.headerValue("content-security-policy")).includes("default-src 'self'"));
            const callback = p.waitForURL(/\/admin\/callback/);
            await click(p,"Get started");
            await local(p);
            await click(p,"Continue");
            await callback;
            await p.getByText("Synapse version",{exact:true}).waitFor();
        } else {
            await p.goto(host);
            await click(p,"Sign in");
            await click(p,"Continue");
            await local(p);
            await click(p,"Continue");
            await p.waitForURL(u => !u.pathname.startsWith("/auth/"));
            const admin = await (await newContext()).newPage();
            await admin.goto(host + "/admin/");
            await click(admin,"Sign in with OIDC");
            await local(admin);
            await click(admin,"Continue");
            await admin.getByText("Registration tokens",{exact:true}).first().waitFor();
            await invitation(await (await newContext()).newPage());
        }
        console.log("Browser checks passed", mode);
    } finally { await browser.close(); }
})().catch(error => { console.error(mode, error.name, error.stack.split("\n").filter(l=>l.includes("browser.cjs:"))); process.exitCode = 1; });
