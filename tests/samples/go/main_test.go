package main

import "testing"

func TestAdds(t *testing.T) {
	if 1+1 != 2 {
		t.Fail()
	}
}
