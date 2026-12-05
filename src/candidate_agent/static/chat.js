"use strict";

(() => {
    const app = document.getElementById("chat-app");
    const byId = (id) => document.getElementById(id);
    const ui = {
        accessForm: byId("access-form"), token: byId("reviewer-token"), verify: byId("verify-access"),
        logout: byId("logout"), refresh: byId("refresh-access"), accessStatus: byId("access-status"),
        accessSummary: byId("access-summary"), expiry: byId("expires-at"), max: byId("max-queries"),
        remaining: byId("remaining-queries"), quota: byId("quota-snapshot"), accessWait: byId("access-wait"),
        accessError: byId("access-error"), accessRequest: byId("access-request-panel"),
        accessRequestId: byId("access-request-id"), copyAccessId: byId("copy-access-request"),
        accessCopyStatus: byId("access-request-copy-status"), chatForm: byId("chat-form"),
        fields: byId("chat-fields"),
        question: byId("question"), count: byId("question-count"), send: byId("send-question"),
        cancel: byId("cancel-chat"), chatHint: byId("chat-access-hint"), chatWait: byId("chat-wait"),
        activity: byId("chat-activity"), chatError: byId("error-message"), answer: byId("answer-panel"),
        answerText: byId("answer-text"), answerStatus: byId("answer-status"),
        privacyResult: byId("privacy-result"), evidence: byId("evidence-panel"),
        evidenceList: byId("evidence-list"), request: byId("request-panel"), requestId: byId("request-id"),
        copyId: byId("copy-request"), idCopyStatus: byId("request-copy-status"),
        recovery: byId("recovery-request"), guidance: byId("recovery-guidance"),
        copyRecovery: byId("copy-recovery"), copyStatus: byId("copy-status"),
    };

    const questionLimit = Number(app.dataset.questionLimit);
    const timeoutMs = Number(app.dataset.timeoutMs);
    const rateWindow = Number(app.dataset.rateWindowSeconds);
    const expiryFormat = new Intl.DateTimeFormat("pl-PL", {
        dateStyle: "long", timeStyle: "short", timeZone: "Europe/Warsaw",
    });
    const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
    const utcExpiry = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/;
    const defaultGuidance = "Skontaktuj się z opiekunem w dotychczasowej korespondencji rekrutacyjnej.";
    const accessRequest = "Dzień dobry, proszę o pomoc w uzyskaniu dostępu do asystenta rekrutacyjnego.";
    const budgetRequest = "Dzień dobry, proszę o informację o dostępności asystenta po wyczerpaniu wspólnego limitu.";
    const statusLabels = {
        answered: "Odpowiedź na podstawie CV",
        partially_answered: "Odpowiedź częściowa",
        unknown: "Brak informacji w CV",
        out_of_scope: "Pytanie poza zakresem",
        privacy_restricted: "Ochrona prywatności",
    };
    const errorMessages = {
        invalid_credential: "Nie można potwierdzić dostępu. Sprawdź token lub poproś o pomoc.",
        credential_expired: "Token wygasł. Poproś o nowy token.",
        insufficient_scope: "Ten token nie uprawnia do wykonania tej czynności.",
        body_too_large: "Treść żądania jest zbyt duża. Skróć pytanie.",
        unsupported_media_type: "Serwer odrzucił format żądania.",
        invalid_question: "Pytanie ma nieprawidłowy format lub zawiera niedozwoloną treść.",
        rate_limited: "Limit zapytań został przekroczony.",
        credential_quota_exhausted: "Wykorzystano limit prób tego tokena. Poproś o nowy token.",
        global_call_limit: "Wykorzystano wspólny limit prób. Nowy token go nie odnawia. Skontaktuj się z opiekunem rekrutacji.",
        cost_limit: "Wykorzystano wspólny budżet. Nowy token go nie odnawia. Skontaktuj się z opiekunem rekrutacji.",
        invalid_provider_response: "Nie udało się potwierdzić poprawności odpowiedzi.",
        service_unavailable: "Usługa jest chwilowo niedostępna.",
        request_timeout: "Przekroczono czas obsługi żądania.",
    };
    const recoveryActions = {
        request_new_token: "O pomoc lub nowy token poproś w dotychczasowej korespondencji rekrutacyjnej.",
        retry_later: "Spróbuj ponownie samodzielnie po upływie czasu oczekiwania.",
        contact_owner: "O dostępność zapytaj w dotychczasowej korespondencji. Nowy token nie odnawia wspólnego limitu.",
    };

    let activeToken = "";
    let generation = 0;
    let snapshot = null;
    let snapshotStale = false;
    let quotaExhaustion = null;
    let accessRequestInFlight = null;
    let chatRequestInFlight = null;
    let accessRetryUntil = 0;
    let chatRetryUntil = 0;
    let countdown = null;

    function clearAnswer() {
        ui.answer.hidden = true;
        ui.evidence.hidden = true;
        ui.privacyResult.hidden = true;
        ui.answerText.textContent = "";
        ui.answerStatus.textContent = "";
        ui.evidenceList.replaceChildren();
    }

    function clearErrors() {
        ui.chatError.textContent = "";
        ui.accessError.textContent = "";
        ui.activity.textContent = "";
    }

    function currentExhaustion() {
        return quotaExhaustion || (snapshot?.remaining === 0 ? "credential_quota_exhausted" : null);
    }

    function quotaRecovery() {
        const exhausted = currentExhaustion();
        return exhausted === "credential_quota_exhausted" ? "request_new_token" :
            exhausted ? "contact_owner" : null;
    }

    function setCorrelation(channel, id, action = null) {
        const latestId = id || "";
        const isAccess = channel === "access";
        const field = isAccess ? ui.accessRequestId : ui.requestId;
        const panel = isAccess ? ui.accessRequest : ui.request;
        const button = isAccess ? ui.copyAccessId : ui.copyId;
        const status = isAccess ? ui.accessCopyStatus : ui.idCopyStatus;
        field.value = latestId;
        panel.hidden = !latestId;
        button.disabled = !latestId;
        status.textContent = "";
        ui.copyStatus.textContent = "";
        const message = action === "contact_owner" ? budgetRequest : accessRequest;
        ui.recovery.value = latestId ? `${message} Identyfikator zgłoszenia: ${latestId}.` : message;
        ui.guidance.textContent = action ? recoveryActions[action] : defaultGuidance;
    }

    function clearSession() {
        generation += 1;
        accessRequestInFlight?.abort();
        chatRequestInFlight?.abort();
        accessRequestInFlight = null;
        chatRequestInFlight = null;
        activeToken = "";
        snapshot = null;
        snapshotStale = false;
        quotaExhaustion = null;
        accessRetryUntil = 0;
        chatRetryUntil = 0;
        ui.token.value = "";
        ui.question.value = "";
        clearErrors();
        clearAnswer();
        setCorrelation("access", "");
        setCorrelation("chat", "");
        render();
    }

    function secondsLeft(deadline) {
        return Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
    }

    function render() {
        const verified = Boolean(activeToken && snapshot);
        const accessBusy = Boolean(accessRequestInFlight);
        const chatBusy = Boolean(chatRequestInFlight);
        const accessWait = secondsLeft(accessRetryUntil);
        const chatWait = secondsLeft(chatRetryUntil);
        const length = Array.from(ui.question.value).length;
        const overLimit = length > questionLimit;

        ui.accessForm.hidden = verified;
        ui.accessSummary.hidden = !verified;
        ui.token.disabled = accessBusy;
        ui.verify.disabled = accessBusy || accessWait > 0;
        ui.refresh.hidden = !verified;
        ui.refresh.disabled = !verified || accessBusy || chatBusy || accessWait > 0;
        ui.logout.hidden = !verified && !accessBusy;
        ui.logout.disabled = !verified && !accessBusy;
        const accessStatus = accessBusy ? "Sprawdzanie dostępu…" :
            verified ? "Dostęp zweryfikowany." : "Dostęp niezweryfikowany.";
        if (ui.accessStatus.textContent !== accessStatus) ui.accessStatus.textContent = accessStatus;
        ui.expiry.textContent = verified ? expiryFormat.format(snapshot.expires) : "";
        ui.max.textContent = verified ? String(snapshot.max) : "";
        ui.remaining.textContent = verified ? String(snapshot.remaining) : "";
        ui.quota.textContent = !verified ? "" : snapshotStale ?
            "Stan z ostatniego sprawdzenia może być nieaktualny. Odśwież limit, aby go potwierdzić." :
            "Stan z ostatniego sprawdzenia dostępu.";
        ui.fields.disabled = !verified;
        ui.question.readOnly = chatBusy;
        const exhausted = currentExhaustion();
        ui.chatHint.textContent = !verified ? "Sprawdź dostęp, aby wysłać pytanie." :
            exhausted ? `${errorMessages[exhausted]} Serwer może nadal odmówić odpowiedzi na pytanie o dane prywatne bez zużycia próby.` : "";
        ui.count.textContent = `${length} / ${questionLimit} znaków`;
        ui.count.dataset.overLimit = String(overLimit);
        ui.question.setAttribute("aria-invalid", String(overLimit));
        ui.send.disabled = !verified || accessBusy || chatBusy || chatWait > 0 ||
            overLimit || !ui.question.value.trim();
        ui.send.textContent = chatBusy ? "Wysyłanie…" : "Wyślij pytanie";
        ui.cancel.hidden = !chatBusy;
        ui.cancel.disabled = !chatBusy || chatRequestInFlight.signal.aborted;
        ui.answer.closest(".response").setAttribute("aria-busy", String(chatBusy));
        ui.accessWait.textContent = accessWait ? `Sprawdzenie dostępu za ${accessWait} s.` : "";
        ui.chatWait.textContent = chatWait ? `Kolejne pytanie możesz wysłać za ${chatWait} s.` : "";

        if ((accessWait || chatWait) && countdown === null) {
            countdown = setInterval(render, 1000);
        } else if (!accessWait && !chatWait && countdown !== null) {
            clearInterval(countdown);
            countdown = null;
        }
    }

    function matchedRequestId(data, response) {
        const header = response.headers.get("X-Request-ID");
        return typeof data?.request_id === "string" && uuid.test(data.request_id) && header === data.request_id
            ? data.request_id : "";
    }

    async function request(path, token, controller, body) {
        let timedOut = false;
        const timeout = setTimeout(() => {
            timedOut = true;
            controller.abort();
        }, timeoutMs);
        try {
            const headers = {Authorization: `Bearer ${token}`, Accept: "application/json"};
            if (body !== undefined) headers["Content-Type"] = "application/json";
            const response = await fetch(path, {
                method: body === undefined ? "GET" : "POST",
                headers,
                body,
                credentials: "omit",
                mode: "same-origin",
                cache: "no-store",
                redirect: "error",
                signal: controller.signal,
            });
            let data;
            if (/^application\/json(?:\s*;|$)/i.test(response.headers.get("Content-Type") || "")) {
                try {
                    data = await response.json();
                } catch (error) {
                    if (controller.signal.aborted) throw error;
                }
            }
            if (controller.signal.aborted) return {ok: false, timedOut, cancelled: !timedOut};
            const id = matchedRequestId(data, response);
            const details = id && !response.ok ? data.error : null;
            return {ok: response.status === 200 && Boolean(id), status: response.status, data, id,
                details, retry: response.headers.get("Retry-After")};
        } catch {
            return {ok: false, timedOut, cancelled: controller.signal.aborted && !timedOut};
        } finally {
            clearTimeout(timeout);
        }
    }

    function showError(result, channel) {
        const code = result.details?.code;
        const action = result.details?.recovery_action;
        const knownCode = typeof code === "string" && Object.hasOwn(errorMessages, code);
        let guidance = knownCode && typeof action === "string" && Object.hasOwn(recoveryActions, action)
            ? action : null;
        let message = knownCode ? errorMessages[code] : "Nie udało się odczytać poprawnej odpowiedzi serwera.";

        if (result.timedOut) message = "Przeglądarka przestała czekać na odpowiedź.";
        else if (result.cancelled) message = "Przerwano oczekiwanie.";
        else if (result.status === undefined) message = "Nie udało się nawiązać lub utrzymać połączenia z usługą.";
        else if (result.status === 401) {
            clearSession();
            guidance = "request_new_token";
            if (!knownCode) message = errorMessages.invalid_credential;
        }

        if (channel === "chat" && (result.timedOut || result.cancelled ||
                result.status === undefined || result.status === 504 || (!knownCode && result.status !== 401))) {
            message += " Rozpoczęta operacja mogła już zużyć próbę i nadal trwać. " +
                "Ponowne ręczne wysłanie tworzy nowe żądanie. Stan limitu możesz sprawdzić przyciskiem „Odśwież limit”.";
        }

        if (result.status === 429 && code === "rate_limited") {
            const seconds = /^[1-9][0-9]*$/.test(result.retry || "") ? Number(result.retry) : 0;
            if (Number.isSafeInteger(seconds) && seconds > 0 && seconds <= rateWindow) {
                const retryUntil = performance.now() + seconds * 1000;
                if (channel === "access") accessRetryUntil = retryUntil;
                else chatRetryUntil = retryUntil;
            } else {
                message += " Serwer nie podał prawidłowego czasu oczekiwania.";
            }
        }
        if (result.status === 429 && ["credential_quota_exhausted", "global_call_limit", "cost_limit"].includes(code)) {
            quotaExhaustion = code;
        }
        setCorrelation(channel, result.id, guidance);
        const target = channel === "access" ? ui.accessError : ui.chatError;
        target.textContent = message;
    }

    async function verifyAccess() {
        if (accessRequestInFlight || chatRequestInFlight || secondsLeft(accessRetryUntil)) return;
        const token = activeToken || ui.token.value.trim();
        if (!token) {
            ui.accessError.textContent = "Wpisz token dostępu.";
            return;
        }
        const currentGeneration = generation;
        const controller = new AbortController();
        accessRequestInFlight = controller;
        clearErrors();
        setCorrelation("access", "");
        render();

        const result = await request("/v1/access", token, controller);
        const access = result.data;
        const expires = typeof access?.expires_at === "string" && utcExpiry.test(access.expires_at)
            ? Date.parse(access.expires_at) : NaN;
        if (generation !== currentGeneration || accessRequestInFlight !== controller) return;
        accessRequestInFlight = null;
        if (result.ok && Number.isFinite(expires) && Number.isSafeInteger(access.max_queries) &&
                Number.isSafeInteger(access.remaining_queries) && access.remaining_queries >= 0 &&
                access.max_queries >= access.remaining_queries) {
            activeToken = token;
            ui.token.value = "";
            snapshot = {expires, max: access.max_queries, remaining: access.remaining_queries};
            snapshotStale = false;
            setCorrelation("access", result.id, quotaRecovery());
        } else {
            showError(result, "access");
        }
        render();
    }

    async function sendQuestion() {
        if (ui.send.disabled || !activeToken || chatRequestInFlight) return;
        const currentGeneration = generation;
        const controller = new AbortController();
        chatRequestInFlight = controller;
        snapshotStale = true;
        clearErrors();
        clearAnswer();
        setCorrelation("chat", "");
        ui.activity.textContent = "Oczekiwanie na odpowiedź…";
        render();

        const result = await request("/v1/chat", activeToken, controller, JSON.stringify({message: ui.question.value}));
        if (generation !== currentGeneration || chatRequestInFlight !== controller) return;
        chatRequestInFlight = null;
        ui.activity.textContent = "";
        const answer = result.data;
        const hasEvidence = ["answered", "partially_answered"].includes(answer?.status);
        if (result.ok && typeof answer.status === "string" && Object.hasOwn(statusLabels, answer.status) &&
                typeof answer.answer === "string" &&
                Array.isArray(answer.evidence) && hasEvidence === (answer.evidence.length > 0) &&
                answer.evidence.every((item) => typeof item?.id === "string" && typeof item.source === "string")) {
            ui.answerText.textContent = answer.answer;
            ui.answerStatus.textContent = statusLabels[answer.status];
            ui.privacyResult.hidden = answer.status !== "privacy_restricted";
            if (hasEvidence) {
                for (const item of answer.evidence) {
                    const row = document.createElement("li");
                    row.textContent = `${item.id} – ${item.source}`;
                    ui.evidenceList.append(row);
                }
            }
            ui.evidence.hidden = !hasEvidence;
            ui.answer.hidden = false;
            setCorrelation("chat", result.id, quotaRecovery());
        } else {
            showError(result, "chat");
        }
        render();
    }

    async function copy(field, status) {
        const currentGeneration = generation;
        const value = field.value;
        status.textContent = "";
        try {
            if (!navigator.clipboard) throw new Error();
            await navigator.clipboard.writeText(value);
            if (generation === currentGeneration && field.value === value) status.textContent = "Skopiowano.";
        } catch {
            if (generation !== currentGeneration || field.value !== value) return;
            field.focus();
            field.select();
            status.textContent = "Nie udało się skopiować automatycznie. Tekst jest zaznaczony do ręcznego skopiowania.";
        }
    }

    ui.accessForm.addEventListener("submit", (event) => {
        event.preventDefault();
        void verifyAccess();
    });
    ui.refresh.addEventListener("click", verifyAccess);
    ui.logout.addEventListener("click", clearSession);
    ui.question.addEventListener("input", render);
    ui.chatForm.addEventListener("submit", (event) => {
        event.preventDefault();
        void sendQuestion();
    });
    ui.cancel.addEventListener("click", () => {
        chatRequestInFlight?.abort();
        render();
    });
    ui.copyId.addEventListener("click", () => void copy(ui.requestId, ui.idCopyStatus));
    ui.copyAccessId.addEventListener("click", () => void copy(ui.accessRequestId, ui.accessCopyStatus));
    ui.copyRecovery.addEventListener("click", () => void copy(ui.recovery, ui.copyStatus));
    window.addEventListener("pagehide", clearSession);
    window.addEventListener("pageshow", (event) => {
        if (event.persisted || (!activeToken && !accessRequestInFlight)) clearSession();
    });
    ui.copyRecovery.disabled = false;
    clearSession();
})();
