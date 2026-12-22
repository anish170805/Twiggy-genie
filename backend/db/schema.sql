-- Twiggy Genie schema. Safe to run again.

CREATE TABLE IF NOT EXISTS users (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email           text UNIQUE,
    name            text,
    password_hash   text,
    address         text,
    city            text NOT NULL,
    lat             double precision,
    lng             double precision,
    diet            text NOT NULL CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens       text[] NOT NULL DEFAULT '{}',
    default_budget  integer CHECK (default_budget > 0),
    is_eval         boolean NOT NULL DEFAULT false,
    is_active       boolean NOT NULL DEFAULT true,
    failed_attempts integer NOT NULL DEFAULT 0,
    locked_until    timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    session_id  uuid PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    revoked_at  timestamptz
);

CREATE TABLE IF NOT EXISTS api_tokens (
    token_hash  text PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    revoked_at  timestamptz
);

CREATE TABLE IF NOT EXISTS restaurants (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    city        text NOT NULL,
    cuisine     text NOT NULL,
    description text NOT NULL,
    lat         double precision NOT NULL,
    lng         double precision NOT NULL,
    rating      numeric(2, 1) NOT NULL,
    open_hours  text NOT NULL,
    is_open     boolean NOT NULL,
    price_band  integer NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
    id            text PRIMARY KEY,
    restaurant_id text NOT NULL REFERENCES restaurants (id),
    name          text NOT NULL,
    veg_type      text NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly boolean NOT NULL,
    spice_level   integer NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
    allergens     text[] NOT NULL,
    price         integer NOT NULL CHECK (price > 0),
    prep_minutes  integer NOT NULL CHECK (prep_minutes >= 0),
    rating        numeric(2, 1) NOT NULL
);

CREATE TABLE IF NOT EXISTS carts (
    user_id         uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    restaurant_id   text REFERENCES restaurants (id),
    extra_diet      text CHECK (extra_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    extra_allergens text[] NOT NULL DEFAULT '{}',
    stated_budget   integer CHECK (stated_budget > 0),
    version         integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id uuid NOT NULL REFERENCES carts (user_id) ON DELETE CASCADE,
    dish_id text NOT NULL REFERENCES dishes (id),
    qty     integer NOT NULL CHECK (qty > 0),
    PRIMARY KEY (user_id, dish_id)
);

CREATE TABLE IF NOT EXISTS confirmations (
    id         text PRIMARY KEY,
    user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    cart_hash  text NOT NULL,
    total      integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at    timestamptz
);

CREATE TABLE IF NOT EXISTS orders (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    restaurant_id   text NOT NULL REFERENCES restaurants (id),
    confirmation_id text NOT NULL UNIQUE REFERENCES confirmations (id),
    total           integer NOT NULL,
    address         text NOT NULL,
    status          text NOT NULL DEFAULT 'PLACED' CHECK (status IN
        ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
    eta_minutes     integer NOT NULL,
    placed_at       timestamptz NOT NULL DEFAULT now(),
    cancelled_at    timestamptz
);

CREATE TABLE IF NOT EXISTS order_items (
    order_id   uuid NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    dish_id    text NOT NULL REFERENCES dishes (id),
    name       text NOT NULL,
    unit_price integer NOT NULL,
    qty        integer NOT NULL CHECK (qty > 0),
    PRIMARY KEY (order_id, dish_id)
);

CREATE TABLE IF NOT EXISTS conversations (
    conversation_id text PRIMARY KEY,
    user_id         uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title           text NOT NULL DEFAULT 'New chat',
    pending_order   jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS messages (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id text NOT NULL REFERENCES conversations (conversation_id) ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('user', 'assistant')),
    content         text NOT NULL,
    tool_trace      jsonb NOT NULL DEFAULT '[]',
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_restaurants_city ON restaurants (city);
CREATE INDEX IF NOT EXISTS ix_dishes_restaurant ON dishes (restaurant_id);
CREATE INDEX IF NOT EXISTS ix_dishes_price ON dishes (price);
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders (user_id);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_user ON auth_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_conversations_user ON conversations (user_id);
CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages (conversation_id);

-- No policies on purpose: blocks Supabase's public Data API. The backend owns the tables.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE restaurants ENABLE ROW LEVEL SECURITY;
ALTER TABLE dishes ENABLE ROW LEVEL SECURITY;
ALTER TABLE carts ENABLE ROW LEVEL SECURITY;
ALTER TABLE cart_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
