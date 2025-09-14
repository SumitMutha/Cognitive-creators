document.getElementById('loginForm').addEventListener('submit', async function(event) {
    event.preventDefault();

    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    const loginBtn = document.getElementById('loginBtn');
    const errorMessage = document.getElementById('error-message');

    loginBtn.disabled = true;
    errorMessage.style.display = 'none';
    
    const formData = new FormData();
    formData.append('username', username);
    formData.append('password', password);

    try {
        const response = await fetch('http://127.0.0.1:8000/login', {
            method: 'POST',
            body: formData,
        });

        if (response.ok) {
            const data = await response.json();
            localStorage.setItem('auth_token', data.access_token);
            window.location.href = 'index.html';
        } else {
            const errorData = await response.json();
            errorMessage.textContent = errorData.detail || 'Login failed.';
            errorMessage.style.display = 'block';
        }
    } catch (error) {
        errorMessage.textContent = 'A network error occurred. Please try again.';
        errorMessage.style.display = 'block';
        console.error('Error:', error);
    } finally {
        loginBtn.disabled = false;
    }
});