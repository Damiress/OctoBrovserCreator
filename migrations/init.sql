-- Database initialization script
-- PostgreSQL 15+

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Agents table
CREATE TABLE IF NOT EXISTS agents (
    agent_id UUID PRIMARY KEY,
    hostname VARCHAR(100) NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_agents_hostname ON agents(hostname);
CREATE INDEX idx_agents_last_seen ON agents(last_seen DESC);

-- Chat-agent bindings
CREATE TABLE IF NOT EXISTS bindings (
    chat_id VARCHAR(50) NOT NULL,
    agent_id UUID NOT NULL,
    bound_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (chat_id, agent_id),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE
);

CREATE INDEX idx_bindings_chat_id ON bindings(chat_id);
CREATE INDEX idx_bindings_agent_id ON bindings(agent_id);

-- Profiles table
CREATE TABLE IF NOT EXISTS profiles (
    profile_id VARCHAR(100) PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    agent_id UUID NOT NULL,
    chat_id VARCHAR(50) NOT NULL,
    status VARCHAR(20) NOT NULL,
    geolocation JSONB,
    proxy JSONB,
    fingerprint_mode VARCHAR(20) NOT NULL DEFAULT 'noise',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    error_message TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE
);

CREATE INDEX idx_profiles_chat_id ON profiles(chat_id);
CREATE INDEX idx_profiles_agent_id ON profiles(agent_id);
CREATE INDEX idx_profiles_status ON profiles(status);
CREATE INDEX idx_profiles_created_at ON profiles(created_at DESC);

-- Profile counters (Redis-backed, but can fallback to PostgreSQL)
CREATE TABLE IF NOT EXISTS profile_counters (
    hostname VARCHAR(100) PRIMARY KEY,
    counter INTEGER NOT NULL DEFAULT 0
);

-- Function to get next profile index
CREATE OR REPLACE FUNCTION get_next_profile_index(p_hostname VARCHAR)
RETURNS INTEGER AS $$
DECLARE
    next_val INTEGER;
BEGIN
    INSERT INTO profile_counters (hostname, counter)
    VALUES (p_hostname, 1)
    ON CONFLICT (hostname)
    DO UPDATE SET counter = profile_counters.counter + 1
    RETURNING counter INTO next_val;
    
    RETURN next_val;
END;
$$ LANGUAGE plpgsql;

-- Trigger to update updated_at
CREATE OR REPLACE FUNCTION update_modified_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_profiles_modtime
    BEFORE UPDATE ON profiles
    FOR EACH ROW
    EXECUTE FUNCTION update_modified_column();

-- Views for monitoring
CREATE OR REPLACE VIEW online_agents AS
SELECT 
    agent_id,
    hostname,
    last_seen,
    EXTRACT(EPOCH FROM (NOW() - last_seen)) AS seconds_since_last_seen,
    CASE 
        WHEN EXTRACT(EPOCH FROM (NOW() - last_seen)) < 300 THEN true 
        ELSE false 
    END AS is_online
FROM agents
ORDER BY last_seen DESC;

CREATE OR REPLACE VIEW profile_stats AS
SELECT 
    status,
    COUNT(*) AS count,
    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '1 hour') AS last_hour,
    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '24 hours') AS last_24h
FROM profiles
GROUP BY status;

-- Grant permissions
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO postgres;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO postgres;