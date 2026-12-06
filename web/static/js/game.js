
(() => {
    "use strict";

    const SERVER_URL =
        "https://approaches-contributor-taylor-cars.trycloudflare.com";

    const socket = io(SERVER_URL, {
        reconnection: true,
        timeout: 10000,
        transports: ["websocket", "polling"]
    });

    const $ = id => document.getElementById(id);

    const statusText = $("status");
    const connectionDot = $("connection-dot");
    const nameInput = $("player-name");
    const roomInput = $("room-code-input");
    const hostButton = $("host-game");
    const joinButton = $("join-game");
    const leaveButton = $("leave-game");
    const multiplayerStatus = $("multiplayer-status");
    const roomDisplay = $("display-room-code");
    const playerList = $("player-list");
    const copyButton = $("copy-code");

    const form = $("command-form");
    const commandInput = $("command");
    const output = $("output");

    let currentRoom = null;
    let currentPlayers = [];

    function message(text, type = "system") {
        if (!output) return;

        const line = document.createElement("div");
        line.className = `console-line console-line-${type}`;
        line.textContent = String(text);
        output.appendChild(line);
        output.scrollTop = output.scrollHeight;
    }

    function playerName() {
        return (nameInput?.value || "Player").trim().slice(0, 20)
            || "Player";
    }

    function setStatus(text, connected = socket.connected) {
        if (statusText) statusText.textContent = text;

        if (connectionDot) {
            connectionDot.style.color = connected ? "green" : "red";
        }
    }

    function emitWithAck(event, data = {}) {
        return new Promise((resolve, reject) => {
            if (!socket.connected) {
                reject(new Error("Not connected to the multiplayer server."));
                return;
            }

            socket.timeout(10000).emit(event, data, (err, response) => {
                if (err) {
                    reject(new Error("The server did not respond in time."));
                    return;
                }

                if (!response) {
                    reject(new Error("The server returned no response."));
                    return;
                }

                if (response.success === false || response.error) {
                    reject(new Error(response.error || "Request failed."));
                    return;
                }

                resolve(response);
            });
        });
    }

    function renderPlayers(players = []) {
        currentPlayers = players;

        if (!playerList) return;

        playerList.replaceChildren();

        for (const player of players) {
            const li = document.createElement("li");
            const name = player.name || "Player";

            li.textContent = name
                + (player.isHost ? " (Host)" : "")
                + (player.ready ? " — Ready" : "");

            playerList.appendChild(li);
        }

        if (multiplayerStatus) {
            multiplayerStatus.textContent =
                `${players.length} player(s) in the room`;
        }
    }

    function applyRoom(response) {
        currentRoom = response.code || response.roomCode || currentRoom;

        if (roomDisplay) {
            roomDisplay.textContent = currentRoom || "Room joined";
        }

        if (roomInput && currentRoom) {
            roomInput.value = currentRoom;
        }

        renderPlayers(response.players || []);

        message(`Room ${currentRoom || ""} is ready.`, "success");
    }

    socket.on("connect", () => {
        setStatus("Connected to multiplayer server", true);
        message("Connected to Sniper Net multiplayer.");
    });

    socket.on("disconnect", reason => {
        setStatus(`Disconnected: ${reason}`, false);
        message("Connection lost. Reconnecting...");
    });

    socket.on("connect_error", error => {
        setStatus("Cannot connect to multiplayer server", false);
        message(`Connection error: ${error.message}`, "error");
    });

    socket.on("room:update", data => {
        if (data?.players) renderPlayers(data.players);
    });

    socket.on("room:host-changed", () => {
        message("The room host has changed.");
    });

    socket.on("player:moved", data => {
        // Existing game movement can be connected here.
        // The server currently sends player movement events.
        if (data?.playerId) {
            message(`Player movement received: ${data.playerId}`);
        }
    });

    hostButton?.addEventListener("click", async () => {
        try {
            const response = await emitWithAck("room:host", {
                name: playerName()
            });

            applyRoom(response);
        } catch (error) {
            message(`Could not host room: ${error.message}`, "error");
        }
    });

    joinButton?.addEventListener("click", async () => {
        const code = (roomInput?.value || "").trim().toUpperCase();

        if (!code) {
            message("Enter a room code first.", "error");
            return;
        }

        try {
            const response = await emitWithAck("room:join", {
                code,
                name: playerName()
            });

            applyRoom(response);
        } catch (error) {
            message(`Could not join room: ${error.message}`, "error");
        }
    });

    leaveButton?.addEventListener("click", async () => {
        try {
            await emitWithAck("room:leave", {});
            currentRoom = null;
            currentPlayers = [];

            if (roomDisplay) roomDisplay.textContent = "No room joined";
            if (multiplayerStatus) {
                multiplayerStatus.textContent = "Not in a room";
            }

            renderPlayers([]);
            message("You left the room.");
        } catch (error) {
            message(`Could not leave room: ${error.message}`, "error");
        }
    });

    copyButton?.addEventListener("click", async () => {
        if (!currentRoom) {
            message("Host or join a room first.", "error");
            return;
        }

        try {
            await navigator.clipboard.writeText(currentRoom);
            message("Room code copied!");
        } catch {
            message(`Your room code is: ${currentRoom}`);
        }
    });

    form?.addEventListener("submit", event => {
        event.preventDefault();

        const command = (commandInput?.value || "").trim();
        if (!command) return;

        message(`> ${command}`, "command");
        message("This console is not yet connected to gameplay commands.");
        commandInput.value = "";
    });

    setStatus("Connecting to multiplayer server...", false);
})();
