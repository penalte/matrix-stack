// Runs inside Chromium's disposable container. Only the two test services are needed.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const [url, media, nodeIP] = process.argv.slice(2);
async function post(path, body, token) {
    const headers = {"Content-Type": "application/json"};
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(url + "/_matrix/client/" + path, {method: "POST", headers, body: JSON.stringify(body)});
    assert(response.ok, path + " " + response.status);
    return response.json();
}
async function account(user) {
    const password = process.env.TEST_PASSWORD;
    return post("v3/login", {type:"m.login.password", identifier: {type:"m.id.user", user}, password});
}

async function start(page, token, relay) {
    await page.evaluate(async ({token, relay, nodeIP}) => {
        const {Room, RoomEvent} = LivekitClient;
        const room = new Room();
        window.meeting = room;
        window.incoming = null;
        room.on(RoomEvent.TrackSubscribed, track => { window.incoming = track; });
        await room.connect("ws://" + nodeIP + ":8080/livekit/sfu", token, {rtcConfig: {iceTransportPolicy: relay ? "relay" : "all"}});
        const canvas = document.createElement("canvas");
        canvas.width = 160;
        canvas.height = 120;
        const pen = canvas.getContext("2d");
        const timer = setInterval(() => {
            pen.fillStyle = "hsl(" + Date.now() % 360 + " 60% 50%)";
            pen.fillRect(0, 0, canvas.width, canvas.height);
        }, 80);
        room.on(RoomEvent.Disconnected, () => clearInterval(timer));
        await room.localParticipant.publishTrack(canvas.captureStream(12).getVideoTracks()[0]);
    }, {token, relay, nodeIP});
}

async function received(page, relay) {
    await page.waitForFunction(async relay => {
        if (!window.incoming) return false;
        const report = await incoming.getRTCStatsReport();
        if (!report) return false;
        const rows = [...report.values()];
        const transport = rows.find(row => row.type === "transport" && row.selectedCandidatePairId);
        if (!transport) return false;
        const pair = report.get(transport.selectedCandidatePairId);
        if (relay && report.get(pair.localCandidateId)?.candidateType !== "relay") return false;
        const stats = rows.find(row => row.type === "inbound-rtp" && row.kind === "video");
        if (!stats?.framesDecoded) return false;
        if (!window.sample) window.sample = stats.bytesReceived;
        return stats.bytesReceived > window.sample;
    }, relay, {timeout: 35000});
    await page.evaluate(() => { window.sample = null; });
}

(async () => {
    const clients = [await account("caller"), await account("receiver")];
    const {room_id} = await post("v3/createRoom", {invite:[clients[1].user_id]}, clients[0].access_token);
    await post("v3/join/" + encodeURIComponent(room_id), {}, clients[1].access_token);
    const grant = async client => (await post("v1/rtc/livekit/get_token",
        {url: media, room_id, slot_id:"m.call#room", member_id:client.device_id}, client.access_token)).jwt;
    const browser = await chromium.launch({args:["--unsafely-treat-insecure-origin-as-secure=http://" + nodeIP + ":8080","--no-proxy-server",
        "--disable-background-timer-throttling","--disable-renderer-backgrounding"]});
    try {
        const pages = await Promise.all(clients.map(async () => {
            const page = await browser.newPage();
            await page.goto("http://" + nodeIP + ":8080/livekit/sfu/");
            await page.addScriptTag({path: require.resolve("livekit-client")});
            return page;
        }));
        const join = async index => start(pages[index], await grant(clients[index]), index === 1);
        const verify = async () => {
            await Promise.all(pages.map((page, i) => received(page, i === 1)));
            console.log("Both peers receiving video");
            await new Promise(resolve => setTimeout(resolve, 3000));
        };
        await join(0);
        await join(1);
        await verify();
        await pages[1].evaluate(() => meeting.disconnect());
        await pages[0].evaluate(() => { window.incoming = null; });
        await join(1);
        await verify();
        await Promise.all(pages.map(page => page.evaluate(() => meeting.disconnect())));
        console.log("Two-way decoded media, forced relay and reconnect passed");
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error.message.split("?")[0]); process.exitCode = 1; });
