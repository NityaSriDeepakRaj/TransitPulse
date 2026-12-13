"use client";

import React from "react";
import { AdminDashboard } from "@/components/AdminDashboard";
import { AuthProvider } from "@/context/AuthContext";

export default function HomePage() {
  return (
    <AuthProvider>
      <AdminDashboard />
    </AuthProvider>
  );
}
