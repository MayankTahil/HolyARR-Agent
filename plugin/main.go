package main

import (
	"context"
	"log"
	"os"
	"os/signal"
	"syscall"
)

func main() {
	log.SetFlags(log.Ltime)
	log.SetPrefix("holyarr-agent: ")

	target := os.Getenv("HOLYARRS_PLUGIN_TARGET")
	token := os.Getenv("HOLYARRS_PLUGIN_TOKEN")
	if target == "" || token == "" {
		log.Fatal("HOLYARRS_PLUGIN_TARGET and HOLYARRS_PLUGIN_TOKEN must be set")
	}
	agentURL := os.Getenv("HOLYARRS_PLUGIN_SETTING_AGENT_URL")
	agentToken := os.Getenv("HOLYARRS_PLUGIN_SETTING_AGENT_TOKEN")
	dataDir := os.Getenv("HOLYARRS_PLUGIN_DATA")
	workspace := os.Getenv("HOLYARRS_PLUGIN_FOLDER_WORKSPACE")

	hc := newHolyarrsClient(target, token)
	var forward func(ctx context.Context, sessionID, message string) error
	if agentURL == "" || agentToken == "" {
		log.Println("agent URL or token not set; event forwarding disabled, widget still runs")
		forward = func(_ context.Context, sessionID, _ string) error {
			log.Printf("event %s dropped: agent not configured", sessionID)
			return nil
		}
	} else {
		ac := newAgentClient(agentURL, agentToken)
		forward = ac.chat
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	go runWidgetLoop(ctx, hc, workspace)

	d := newDispatcher(dataDir, forward)
	done := make(chan error, 1)
	go func() { done <- readEvents(ctx, os.Stdin, d) }()
	select {
	case <-ctx.Done():
		log.Println("signal received; exiting")
		return
	case err := <-done:
		if err != nil {
			log.Printf("event reader: %v", err)
		}
	}
	d.Wait()
	stop()
	log.Println("stdin closed; exiting")
}
