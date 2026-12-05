const loginForm = document.getElementById("loginForm");

if (loginForm) {
    loginForm.addEventListener("submit", async (event) => {
        event.preventDefault();

        const username = document.getElementById("username");
        const password = document.getElementById("password");
        const error = document.getElementById("loginError");
        const button = document.getElementById("loginButton");

        error.hidden = true;
        button.disabled = true;
        button.textContent = "Signing in...";

        try {
            const response = await fetch("/api/auth/login", {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    username: username.value.trim(),
                    password: password.value
                })
            });

            if (response.status === 401) {
                throw new Error("Invalid username or password.");
            }

            if (!response.ok) {
                throw new Error("Unable to sign in. Please try again.");
            }

            window.location.replace("/");

        } catch (err) {
            error.textContent = err.message;
            error.hidden = false;

        } finally {
            password.value = "";
            button.disabled = false;
            button.textContent = "Sign in";
        }
    });
}


const logoutButton = document.getElementById("logoutButton");

if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
        logoutButton.disabled = true;

        try {
            const response = await fetch("/api/auth/logout", {
                method: "POST",
                credentials: "same-origin"
            });

            if (!response.ok) {
                throw new Error("Logout failed.");
            }

            window.location.replace("/login");

        } catch (err) {
            alert("Unable to log out. Please try again.");
            logoutButton.disabled = false;
        }
    });
}