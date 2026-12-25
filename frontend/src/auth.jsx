import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken()) {
      setReady(true);
      return;
    }
    api.me().then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
  }, []);

  useEffect(() => {
    const onLogout = () => setUser(null);
    window.addEventListener("mediscan:logout", onLogout);
    return () => window.removeEventListener("mediscan:logout", onLogout);
  }, []);

  const finish = (res) => {
    setToken(res.access_token);
    setUser(res.user);
    return res.user;
  };
  const login = useCallback((email, pw) => api.login(email, pw).then(finish), []);
  const register = useCallback((name, email, pw) => api.register(name, email, pw).then(finish), []);
  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  return <AuthContext.Provider value={{ user, ready, login, register, logout }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
