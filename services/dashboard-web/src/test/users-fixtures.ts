import type { AdminUser } from "@/lib/users";

export const pendingUser: AdminUser = {
    id: "7d1f0a52-3c64-4e0b-9a52-1f6f0e5b9c01",
    email: "ayse@example.test",
    display_name: "Ayşe Yılmaz",
    role: "user",
    is_active: true,
    created_at: "2026-12-15T09:00:00Z",
    last_login_at: null,
    terms_accepted_at: null,
    invite_status: "pending",
};

export const activeUser: AdminUser = {
    ...pendingUser,
    id: "5a2e6b7c-8d90-4f1a-b2c3-d4e5f6a7b8c9",
    email: "mehmet@example.test",
    display_name: "Mehmet Kaya",
    invite_status: "accepted",
    last_login_at: "2026-12-16T10:30:00Z",
    terms_accepted_at: "2026-12-16T10:31:00Z",
};
