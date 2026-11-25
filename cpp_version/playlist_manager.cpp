/*
 * ============================================================================
 *                     MUSIC PLAYLIST MANAGER  (DSA Project)
 * ============================================================================
 *
 *  Data structures & algorithms used (all implemented by hand, no STL
 *  containers or std::sort):
 *
 *   1. DOUBLY LINKED LIST  -> the playlist itself.
 *        Each song node has a `next` and `prev` pointer, so the player can
 *        skip FORWARD (next) and BACKWARD (prev) in O(1).
 *
 *   2. STACK (linked-list based) -> two separate stacks:
 *        a) History stack  : every song played is pushed; the top is the
 *                            most recently played song (LIFO).
 *        b) Undo stack     : every deleted song (plus its old position) is
 *                            pushed; "Undo delete" pops it and re-inserts it.
 *
 *   3. SORTING -> MERGE SORT on the linked list, O(n log n).
 *        Sort by: song title, artist, duration, or times played.
 *        Merge sort is chosen because it works naturally on linked lists
 *        (no random access needed) and is stable.
 *
 *  Compile:   g++ -std=c++11 -o playlist_manager playlist_manager.cpp
 *  Run:       ./playlist_manager      (Windows: playlist_manager.exe)
 * ============================================================================
 */

#include <iostream>
#include <string>
#include <cstdio>
#include <cstdlib>
#include <cctype>

using namespace std;

// ============================================================================
//  Song record
// ============================================================================
struct Song {
    int    id;
    string title;
    string artist;
    int    duration;   // length in seconds
    int    playCount;  // how many times this song has been played
};

// Helper: format seconds as m:ss  (avoids std::to_string, broken on old MinGW)
string formatTime(int seconds) {
    char buf[16];
    sprintf(buf, "%d:%02d", seconds / 60, seconds % 60);
    return string(buf);
}

// Helper: lowercase copy of a string (for case-insensitive compare / search)
string toLower(const string& s) {
    string r = s;
    for (size_t i = 0; i < r.size(); i++) r[i] = (char)tolower((unsigned char)r[i]);
    return r;
}

void printSongLine(const Song& s, bool isCurrent) {
    printf("  %s %-3d %-28s %-20s %6s   played %d\n",
           isCurrent ? ">>" : "  ",
           s.id,
           s.title.substr(0, 28).c_str(),
           s.artist.substr(0, 20).c_str(),
           formatTime(s.duration).c_str(),
           s.playCount);
}

// ============================================================================
//  STACK  (singly linked list, push/pop at the head -> O(1))
// ============================================================================
template <typename T>
class Stack {
    struct Node {
        T     data;
        Node* next;
        Node(const T& d, Node* n) : data(d), next(n) {}
    };
    Node* topNode;
    int   count;

public:
    Stack() : topNode(NULL), count(0) {}
    ~Stack() { clear(); }

    void push(const T& value) {              // O(1)
        topNode = new Node(value, topNode);
        count++;
    }

    bool pop(T& out) {                       // O(1)
        if (isEmpty()) return false;
        Node* temp = topNode;
        out = temp->data;
        topNode = temp->next;
        delete temp;
        count--;
        return true;
    }

    bool peek(T& out) const {                // O(1)
        if (isEmpty()) return false;
        out = topNode->data;
        return true;
    }

    bool isEmpty() const { return topNode == NULL; }
    int  size()    const { return count; }

    void clear() {
        T dummy;
        while (pop(dummy)) {}
    }

    // Walk from top to bottom (most recent first) without popping.
    template <typename Func>
    void forEach(Func f) const {
        int i = 1;
        for (Node* n = topNode; n != NULL; n = n->next) f(n->data, i++);
    }
};

// What we remember about a deleted song so it can be restored.
struct DeletedSong {
    Song song;
    int  position;   // 0-based index it had in the playlist
};

// ============================================================================
//  PLAYLIST  (doubly linked list)
// ============================================================================
enum SortKey { BY_TITLE, BY_ARTIST, BY_DURATION, BY_PLAYCOUNT };

class Playlist {
    struct Node {
        Song  song;
        Node* prev;
        Node* next;
        Node(const Song& s) : song(s), prev(NULL), next(NULL) {}
    };

    Node* head;
    Node* tail;
    Node* current;   // the song the "player" is on
    int   count;
    int   nextId;

    Stack<Song>        history;   // recently played
    Stack<DeletedSong> undoStack; // deleted songs, for undo

public:
    Playlist() : head(NULL), tail(NULL), current(NULL), count(0), nextId(1) {}

    ~Playlist() {
        Node* n = head;
        while (n) { Node* nx = n->next; delete n; n = nx; }
    }

    int size() const { return count; }

    // ------------------------------------------------------------------
    //  Insertion
    // ------------------------------------------------------------------
    // Add at the end of the list: O(1) thanks to the tail pointer.
    void addSong(const string& title, const string& artist, int duration) {
        Song s;
        s.id = nextId++;
        s.title = title;
        s.artist = artist;
        s.duration = duration;
        s.playCount = 0;
        appendNode(new Node(s));
    }

private:
    void appendNode(Node* node) {
        node->prev = tail;
        node->next = NULL;
        if (tail) tail->next = node; else head = node;
        tail = node;
        count++;
        if (!current) current = head;
    }

    // Insert node so that it ends up at 0-based index `pos` : O(n)
    void insertAt(Node* node, int pos) {
        if (pos <= 0 || head == NULL) {               // at the front
            node->prev = NULL;
            node->next = head;
            if (head) head->prev = node; else tail = node;
            head = node;
            count++;
            if (!current) current = head;
            return;
        }
        if (pos >= count) { appendNode(node); return; } // at the end

        Node* at = head;                               // node currently at pos
        for (int i = 0; i < pos; i++) at = at->next;
        node->next = at;
        node->prev = at->prev;
        at->prev->next = node;
        at->prev = node;
        count++;
    }

    Node* findById(int id, int& index) const {
        index = 0;
        for (Node* n = head; n; n = n->next, index++)
            if (n->song.id == id) return n;
        index = -1;
        return NULL;
    }

public:
    // ------------------------------------------------------------------
    //  Deletion (+ push onto undo stack)
    // ------------------------------------------------------------------
    bool deleteSong(int id) {
        int index;
        Node* target = findById(id, index);
        if (!target) return false;

        // If we're deleting the song that is "current", move current first.
        if (current == target) current = target->next ? target->next : target->prev;

        // Unlink from the doubly linked list: O(1) once found.
        if (target->prev) target->prev->next = target->next; else head = target->next;
        if (target->next) target->next->prev = target->prev; else tail = target->prev;
        count--;

        DeletedSong d;
        d.song = target->song;
        d.position = index;
        undoStack.push(d);           // remember for undo

        delete target;
        return true;
    }

    // Pop the most recently deleted song and put it back where it was.
    bool undoDelete(Song& restored) {
        DeletedSong d;
        if (!undoStack.pop(d)) return false;
        insertAt(new Node(d.song), d.position);
        restored = d.song;
        return true;
    }

    int undoCount() const { return undoStack.size(); }

    // ------------------------------------------------------------------
    //  Player controls (the reason we use a DOUBLY linked list)
    // ------------------------------------------------------------------
    bool playCurrent() {
        if (!current) return false;
        current->song.playCount++;
        history.push(current->song);  // record in history stack
        return true;
    }

    // Skip forward: follow `next`. Wraps around to the start (repeat-all).
    bool next() {
        if (!current) return false;
        current = current->next ? current->next : head;
        return playCurrent();
    }

    // Skip backward: follow `prev`. Wraps around to the end.
    bool previous() {
        if (!current) return false;
        current = current->prev ? current->prev : tail;
        return playCurrent();
    }

    bool jumpTo(int id) {
        int index;
        Node* n = findById(id, index);
        if (!n) return false;
        current = n;
        return playCurrent();
    }

    bool getCurrent(Song& out) const {
        if (!current) return false;
        out = current->song;
        return true;
    }

    // ------------------------------------------------------------------
    //  History (stack)
    // ------------------------------------------------------------------
    void showHistory() const {
        if (history.isEmpty()) { cout << "  (nothing played yet)\n"; return; }
        cout << "  Most recent first (top of stack):\n";
        history.forEach([](const Song& s, int i) {
            printf("  %2d. %-28s - %s\n", i, s.title.c_str(), s.artist.c_str());
        });
    }

    // Pop the latest entry and replay the song before it ("go back in history").
    bool playFromHistory(Song& out) {
        Song last;
        if (!history.pop(last)) return false;       // remove current entry
        Song prevSong;
        if (!history.peek(prevSong)) { history.push(last); return false; }
        int index;
        Node* n = findById(prevSong.id, index);
        if (!n) { history.push(last); return false; } // song was deleted
        history.pop(prevSong);                       // will be re-pushed by play
        current = n;
        playCurrent();
        out = n->song;
        return true;
    }

    void clearHistory() { history.clear(); }

    // ------------------------------------------------------------------
    //  Display & search
    // ------------------------------------------------------------------
    void display() const {
        if (!head) { cout << "  Playlist is empty.\n"; return; }
        printf("     %-3s %-28s %-20s %6s\n", "ID", "TITLE", "ARTIST", "TIME");
        cout << "  ---------------------------------------------------------------------------\n";
        int total = 0;
        for (Node* n = head; n; n = n->next) {
            printSongLine(n->song, n == current);
            total += n->song.duration;
        }
        cout << "  ---------------------------------------------------------------------------\n";
        printf("  %d songs, total length %s   (>> = current song)\n", count, formatTime(total).c_str());
    }

    void displayReverse() const {   // proves the prev links work
        if (!tail) { cout << "  Playlist is empty.\n"; return; }
        for (Node* n = tail; n; n = n->prev) printSongLine(n->song, n == current);
    }

    void search(const string& query) const {
        string q = toLower(query);
        int found = 0;
        for (Node* n = head; n; n = n->next) {
            if (toLower(n->song.title).find(q) != string::npos ||
                toLower(n->song.artist).find(q) != string::npos) {
                printSongLine(n->song, n == current);
                found++;
            }
        }
        if (!found) cout << "  No songs match \"" << query << "\".\n";
    }

    // ------------------------------------------------------------------
    //  MERGE SORT on the doubly linked list  -  O(n log n), stable
    // ------------------------------------------------------------------
    void sort(SortKey key, bool ascending) {
        if (count < 2) return;
        head = mergeSort(head, key, ascending);

        // Merge sort only fixes `next` pointers; rebuild `prev` and `tail`.
        Node* p = NULL;
        for (Node* n = head; n; n = n->next) { n->prev = p; p = n; }
        tail = p;
        // `current` still points at the same node, so playback position survives.
    }

private:
    // Returns true if a should come before b.
    static bool comesBefore(const Song& a, const Song& b, SortKey key, bool asc) {
        int cmp = 0;
        switch (key) {
            case BY_TITLE:     cmp = toLower(a.title).compare(toLower(b.title));   break;
            case BY_ARTIST:    cmp = toLower(a.artist).compare(toLower(b.artist));
                               if (cmp == 0) cmp = toLower(a.title).compare(toLower(b.title));
                               break;
            case BY_DURATION:  cmp = a.duration - b.duration;   break;
            case BY_PLAYCOUNT: cmp = a.playCount - b.playCount; break;
        }
        return asc ? cmp <= 0 : cmp >= 0;   // "<=" keeps the sort stable
    }

    // Split the list in two halves using slow/fast pointers.
    static Node* split(Node* start) {
        Node* slow = start;
        Node* fast = start->next;
        while (fast && fast->next) {
            slow = slow->next;
            fast = fast->next->next;
        }
        Node* second = slow->next;
        slow->next = NULL;
        return second;
    }

    // Merge two sorted lists (iterative, so no deep recursion).
    static Node* merge(Node* a, Node* b, SortKey key, bool asc) {
        Node dummy((Song()));
        Node* t = &dummy;
        while (a && b) {
            if (comesBefore(a->song, b->song, key, asc)) { t->next = a; a = a->next; }
            else                                         { t->next = b; b = b->next; }
            t = t->next;
        }
        t->next = a ? a : b;
        return dummy.next;
    }

    static Node* mergeSort(Node* start, SortKey key, bool asc) {
        if (!start || !start->next) return start;    // 0 or 1 node: sorted
        Node* second = split(start);
        Node* left   = mergeSort(start,  key, asc);
        Node* right  = mergeSort(second, key, asc);
        return merge(left, right, key, asc);
    }
};

// ============================================================================
//  Console input helpers (always read whole lines -> no cin leftovers)
// ============================================================================
string readLine(const string& prompt) {
    cout << prompt;
    string s;
    if (!getline(cin, s)) exit(0);   // end of input -> quit cleanly
    // trim spaces
    size_t a = s.find_first_not_of(" \t\r\n");
    size_t b = s.find_last_not_of(" \t\r\n");
    return (a == string::npos) ? "" : s.substr(a, b - a + 1);
}

int readInt(const string& prompt) {
    while (true) {
        string s = readLine(prompt);
        char* end;
        long v = strtol(s.c_str(), &end, 10);
        if (!s.empty() && *end == '\0') return (int)v;
        cout << "  Please enter a number.\n";
    }
}

// Accepts "3:45" or plain seconds "225".
int readDuration(const string& prompt) {
    while (true) {
        string s = readLine(prompt);
        int m, sec;
        char extra;
        if (sscanf(s.c_str(), "%d:%d%c", &m, &sec, &extra) == 2 && m >= 0 && sec >= 0 && sec < 60)
            return m * 60 + sec;
        if (sscanf(s.c_str(), "%d%c", &sec, &extra) == 1 && sec > 0)
            return sec;
        cout << "  Enter duration as m:ss (e.g. 3:45).\n";
    }
}

void showNowPlaying(const Playlist& p) {
    Song s;
    if (p.getCurrent(s))
        cout << "\n  Now playing: \"" << s.title << "\" by " << s.artist
             << "  [" << formatTime(s.duration) << "]\n";
    else
        cout << "\n  Playlist is empty.\n";
}

void loadSampleSongs(Playlist& p) {
    p.addSong("Blinding Lights",      "The Weeknd",     200);
    p.addSong("Shape of You",         "Ed Sheeran",     233);
    p.addSong("Kesariya",             "Arijit Singh",   268);
    p.addSong("Bohemian Rhapsody",    "Queen",          354);
    p.addSong("Levitating",           "Dua Lipa",       203);
    p.addSong("Tum Hi Ho",            "Arijit Singh",   262);
    p.addSong("Perfect",              "Ed Sheeran",     263);
    p.addSong("Believer",             "Imagine Dragons",204);
}

// ============================================================================
//  Menu
// ============================================================================
void printMenu() {
    cout << "\n================ MUSIC PLAYLIST MANAGER ================\n"
         << "  PLAYLIST (Doubly Linked List)\n"
         << "   1. Show playlist            2. Show playlist in reverse\n"
         << "   3. Add song                 4. Delete song\n"
         << "   5. Search song\n"
         << "  PLAYER\n"
         << "   6. Play current song        7. Next song  >>\n"
         << "   8. Previous song  <<        9. Play song by ID\n"
         << "  STACKS\n"
         << "  10. Recently played history  11. Go back in history\n"
         << "  12. Clear history            13. Undo last delete\n"
         << "  SORTING (Merge Sort)\n"
         << "  14. Sort playlist\n"
         << "   0. Exit\n"
         << "========================================================\n";
}

int main() {
    Playlist playlist;
    loadSampleSongs(playlist);

    cout << "Welcome! 8 sample songs have been loaded.\n";

    while (true) {
        printMenu();
        int choice = readInt("Enter choice: ");
        cout << "\n";

        switch (choice) {
        case 1:
            playlist.display();
            break;

        case 2:
            cout << "  Playlist from last to first (walking prev pointers):\n";
            playlist.displayReverse();
            break;

        case 3: {
            string title = readLine("  Song title : ");
            string artist = readLine("  Artist     : ");
            if (title.empty() || artist.empty()) { cout << "  Title and artist can't be empty.\n"; break; }
            int dur = readDuration("  Duration (m:ss): ");
            playlist.addSong(title, artist, dur);
            cout << "  Added \"" << title << "\" to the end of the playlist.\n";
            break;
        }

        case 4: {
            playlist.display();
            int id = readInt("\n  Enter ID of song to delete: ");
            if (playlist.deleteSong(id))
                cout << "  Song deleted. (Option 13 can undo this.)\n";
            else
                cout << "  No song with ID " << id << ".\n";
            break;
        }

        case 5:
            playlist.search(readLine("  Search title or artist: "));
            break;

        case 6:
            if (playlist.playCurrent()) showNowPlaying(playlist);
            else cout << "  Playlist is empty.\n";
            break;

        case 7:
            if (playlist.next()) showNowPlaying(playlist);
            else cout << "  Playlist is empty.\n";
            break;

        case 8:
            if (playlist.previous()) showNowPlaying(playlist);
            else cout << "  Playlist is empty.\n";
            break;

        case 9: {
            int id = readInt("  Enter song ID: ");
            if (playlist.jumpTo(id)) showNowPlaying(playlist);
            else cout << "  No song with ID " << id << ".\n";
            break;
        }

        case 10:
            playlist.showHistory();
            break;

        case 11: {
            Song s;
            if (playlist.playFromHistory(s)) {
                cout << "  Went back in history.";
                showNowPlaying(playlist);
            } else {
                cout << "  No earlier song in history to go back to.\n";
            }
            break;
        }

        case 12:
            playlist.clearHistory();
            cout << "  History cleared.\n";
            break;

        case 13: {
            Song s;
            if (playlist.undoDelete(s))
                cout << "  Restored \"" << s.title << "\" by " << s.artist
                     << ".  (" << playlist.undoCount() << " more undo(s) available)\n";
            else
                cout << "  Nothing to undo.\n";
            break;
        }

        case 14: {
            cout << "  Sort by:  1. Title   2. Artist   3. Duration   4. Times played\n";
            int k = readInt("  Choice: ");
            if (k < 1 || k > 4) { cout << "  Invalid choice.\n"; break; }
            int o = readInt("  Order:  1. Ascending   2. Descending : ");
            SortKey key = (k == 1) ? BY_TITLE : (k == 2) ? BY_ARTIST
                        : (k == 3) ? BY_DURATION : BY_PLAYCOUNT;
            playlist.sort(key, o != 2);
            cout << "  Sorted using merge sort:\n\n";
            playlist.display();
            break;
        }

        case 0:
            cout << "  Goodbye!\n";
            return 0;

        default:
            cout << "  Invalid choice, try again.\n";
        }
    }
}
