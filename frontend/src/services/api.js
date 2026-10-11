import axios from 'axios';

// Dynamically connect to the hosting machine when accessed from LAN / other computers
const getApiBaseUrl = () => {
  if (import.meta.env.VITE_API_URL) {
    return import.meta.env.VITE_API_URL;
  }
  const host = typeof window !== 'undefined' && window.location.hostname ? window.location.hostname : 'localhost';
  return `http://${host}:8000/api`;
};

export const getToken = () => {
  return sessionStorage.getItem('token') || localStorage.getItem('token');
};

export const getUsername = () => {
  return sessionStorage.getItem('username') || localStorage.getItem('username') || 'User';
};

export const setAuth = (token, username) => {
  sessionStorage.setItem('token', token);
  sessionStorage.setItem('username', username);
  localStorage.setItem('token', token);
  localStorage.setItem('username', username);
};

export const clearAuth = () => {
  sessionStorage.removeItem('token');
  sessionStorage.removeItem('username');
  localStorage.removeItem('token');
  localStorage.removeItem('username');
};

const api = axios.create({
  baseURL: getApiBaseUrl(),
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor to add JWT token
api.interceptors.request.use(
  (config) => {
    const token = getToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor to handle authentication failures
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      clearAuth();
      if (typeof window !== 'undefined' && !window.location.pathname.includes('/login')) {
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export default api;
