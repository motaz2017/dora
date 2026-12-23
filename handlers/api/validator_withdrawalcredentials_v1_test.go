package api

import "testing"

func TestWithdrawalPageBounds(t *testing.T) {
	tests := []struct {
		name string
		length int
		offset, limit int64
		start, end int
	}{
		{"first", 450, 0, 200, 0, 200},
		{"middle", 450, 200, 200, 200, 400},
		{"last", 450, 400, 200, 400, 450},
		{"at end", 450, 450, 200, 450, 450},
		{"past end", 450, 99999, 200, 450, 450},
		{"empty", 0, 0, 200, 0, 0},
		{"negative offset", 450, -1, 200, 0, 200},
		{"huge offset", 450, 9223372036854775807, 200, 450, 450},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			start, end := withdrawalPageBounds(tc.length, tc.offset, tc.limit)
			if start != tc.start || end != tc.end {
				t.Fatalf("got %d:%d, want %d:%d", start, end, tc.start, tc.end)
			}
		})
	}
}
