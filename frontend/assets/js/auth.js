/**
 * Browser login/logout controller. Session tokens are managed by HTTP-only cookies, not local storage.
 */

// This module runs on both pages; only bind controls that exist.
const loginForm = document.getElementById("loginForm");

if (loginForm) {
    loginForm.addEventListener("submit", async (event) => {
        // Send JSON instead of a normal HTML form submission.
        event.preventDefault();

        const username = document.getElementById("username");
        const password = document.getElementById("password");
        const error = document.getElementById("loginError");
        const button = document.getElementById("loginButton");

        // Reset old errors and prevent duplicate login attempts.
        error.hidden = true;
        button.disabled = true;
        button.textContent = "Signing in...";

        try {
            // Same-origin requests allow the browser to process the session cookie.
            const response = await fetch("/api/auth/login", {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-ResolveDesk-Request": "1"
                },
                body: JSON.stringify({
                    username: username.value.trim(),
                    password: password.value
                })
            });

            if (response.status === 429) {
                throw new Error("Too many sign-in attempts. Please try again later.");
            }

            if (response.status === 401) {
                throw new Error("Invalid username or password.");
            }

            if (!response.ok) {
                throw new Error("Unable to sign in. Please try again.");
            }

            // The backend checks the cookie before serving the dashboard.
            window.location.replace("/");

        } catch (err) {
            error.textContent = err.message;
            error.hidden = false;

        } finally {
            // Clear the password field after the attempt, regardless of outcome.
            password.value = "";
            button.disabled = false;
            button.textContent = "Sign in";
        }
    });
}


// The workspace sign-out button revokes the server-side session.
const logoutButton = document.getElementById("logoutButton");

if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
        logoutButton.disabled = true;

        try {
            const response = await fetch("/api/auth/logout", {
                method: "POST",
                credentials: "same-origin",
                headers: { "X-ResolveDesk-Request": "1" }
            });

            if (!response.ok) {
                throw new Error("Logout failed.");
            }

            // Replace the current history entry after logout.
            window.location.replace("/login");

        } catch (err) {
            alert("Unable to log out. Please try again.");
            logoutButton.disabled = false;
        }
    });
}
