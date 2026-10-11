import React from 'react';
import { Navigate } from 'react-router-dom';

import { getToken } from '../services/api';

const AuthGuard = ({ children }) => {
  const token = getToken();
  
  if (!token) {
    // User is not logged in, redirect to login page
    return <Navigate to="/login" replace />;
  }

  return children;
};

export default AuthGuard;
