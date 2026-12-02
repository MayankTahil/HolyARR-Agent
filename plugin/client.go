package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
)

// holyarrsClient talks to the local HolyArrs instance. It uses a transport
// with Proxy: nil so it always goes direct to the loopback address and never
// through the per-plugin HTTP(S)_PROXY that HolyArrs injects for external
// hosts.
type holyarrsClient struct {
	base  string
	token string
	http  *http.Client
}

func newHolyarrsClient(base, token string) *holyarrsClient {
	return &holyarrsClient{
		base:  strings.TrimRight(base, "/"),
		token: token,
		http:  &http.Client{Transport: &http.Transport{Proxy: nil}},
	}
}

// declareWidget PUTs the home card. 204 on success; any 2xx is accepted.
func (c *holyarrsClient) declareWidget(ctx context.Context, card Card) error {
	body, err := json.Marshal(card)
	if err != nil {
		return fmt.Errorf("encode card: %w", err)
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPut, c.base+"/api/v1/plugin-hooks/home-widget", bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 200 && resp.StatusCode < 300 {
		return nil
	}
	b, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
	return fmt.Errorf("declare widget: status %d: %s", resp.StatusCode, strings.TrimSpace(string(b)))
}

// agentClient talks to the agent stack. It uses the default transport so the
// per-plugin proxy environment is honoured for the agent host.
type agentClient struct {
	base  string
	token string
	http  *http.Client
}

func newAgentClient(base, token string) *agentClient {
	return &agentClient{
		base:  strings.TrimRight(base, "/"),
		token: token,
		http:  &http.Client{}, // default transport: proxy-aware via env
	}
}

// chat posts one message to the agent. The timeout is the caller's ctx; the
// response has an "answer" field whose contents this side ignores.
func (c *agentClient) chat(ctx context.Context, message, sessionID string) error {
	body, err := json.Marshal(map[string]string{"message": message, "session_id": sessionID})
	if err != nil {
		return fmt.Errorf("encode chat: %w", err)
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.base+"/v1/chat", bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 200 && resp.StatusCode < 300 {
		return nil
	}
	b, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
	return fmt.Errorf("agent chat: status %d: %s", resp.StatusCode, strings.TrimSpace(string(b)))
}
