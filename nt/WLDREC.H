/* WLDREC.H: the module's records, shared by W2A.C, W2B.C and W2C.C.  Written by hand.

   The shards of src/ describe these records in part, each under its own names, and leave the rest
   as unmodeled storage.  merge.py (RECORDS) gives them these types.  Offsets are those the code uses.  Names
   come from the message a value is printed with (WLD2.MSG) and from the prompt it is read after. */

/* A player: one of the array at players, 0x1a8 bytes; the record of WLD2PYRS.DAT. */
struct wld_player {
  /* +0x00 userid */ char userid[30];          /* 000 the key of the file */
  /* +0x1E name */ char name[30];            /* 01e the name others see; replaced while invisible */
  /* +0x3C real_name */ char real_name[30];       /* 03c the name chosen; put back when invisibility ends */
  /* +0x5A room */ char room[10];            /* 05a the key of the room the player is in */
  /* +0x64 hits */ int hits;                 /* 064 "%d/%d hit points" */
  /* +0x68 last_exit */ int last_exit;            /* 068 1-6: the direction last taken */
  /* +0x6C strength */ int strength;             /* 06c "Str:%d Int:%d Wis:%d Dex:%d Cha:%d Con:%d" */
  /* +0x70 dexterity */ int dexterity;            /* 070 */
  /* +0x74 charisma */ int charisma;             /* 074 */
  /* +0x78 constitution */ int constitution;         /* 078 one less at each death; the last death is at 0 */
  /* +0x7C intelligence */ int intelligence;         /* 07c */
  /* +0x80 wisdom */ int wisdom;               /* 080 */
  /* +0x84 level */ int level;                /* 084 "You are level %d in your class" */
  /* +0x88 experience */ int experience;           /* 088 "You have %s experience" */
  /* +0x8C gold */ int gold;                 /* 08c "You have %s gold" */
  /* +0x90 items */ int items[12];            /* 090 item numbers; the game uses the first six */
  /* +0xC0 charges */ int charges[12];          /* 0c0 what is left of each item's charges */
  /* +0xF0 item_count */ int item_count;           /* 0f0 */
  /* +0xF4 weapon */ int weapon;               /* 0f4 index in items of the readied weapon, or -1 */
  /* +0xF8 pronoun */ char pronoun[4];          /* 0f8 "his" or "her" */
  /* +0xFC max_hits */ int max_hits;             /* 0fc */
  /* +0x100 armor */ int armor;                /* 100 index in items of the armor worn, or -1 */
  /* +0x104 make_mode */ int make_mode;            /* 104 1: "make" mode is on */
  /* +0x108 in_game */ int in_game;              /* 108 1 from the entry to the exit */
  /* +0x10C attack_delay */ int attack_delay;         /* 10c timer: no new attack on a player while above 0 */
  /* +0x110 title */ char title[40];           /* 110 "Okay, your title has been set" */
  /* +0x138 invisible */ int invisible;            /* 138 timer: "You have just turned invisible" */
  /* +0x13C sees_invisible */ int sees_invisible;       /* 13c timer: "the ability to see invisible objects" */
  /* +0x140 blind */ int blind;                /* 140 timer: "You are blind" */
  /* +0x144 cursor */ int cursor;               /* 144 position in a listing or a form */
  /* +0x148 race */ int race;                 /* 148 0 elf, 1 dwarf, 2 human, 3 halfling */
  /* +0x14C home */ char home[15];            /* 14c "You are a %s %s of %s": the town */
  /* +0x15B class_name */ char class_name[15];      /* 15b the same message: "Peasant", ... */
  /* +0x16A god */ char god[14];             /* 16a "You are a follower of %s" */
  /* +0x178 alignment */ int alignment;            /* 178 0-99 in five steps, 50 at the start */
  /* +0x17C look_message */ int look_message;         /* 17c the message that describes the player */
  /* +0x180 class_id */ int class_id;             /* 180 1 ranger, 2 thief, 3 mage, 4 warrior, 5 cleric, 6 druid */
  /* +0x184 bank_gold */ int bank_gold;            /* 184 "You have %s gold in your account" */
  /* +0x188 script_flags */ int script_flags;         /* 188 22 bits that scripts set, clear and test */
  /* +0x18C light */ int light;                /* 18c timer: "The light source flickers, and fades out" */
  /* +0x190 theft_guard */ int theft_guard;          /* 190 timer: "Your theft protection wears off" */
  /* +0x194 shield */ int shield;               /* 194 timer: "Your magical shield has worn off" */
  /* +0x198 rest_delay */ int rest_delay;           /* 198 timer: "Sorry, you can't rest now" */
  /* +0x19C prompt_off */ int prompt_off;           /* 19c 1: "auto-prompting is now OFF" */
  /* +0x1A0 auto_combat */ int auto_combat;          /* 1a0 1: "auto-combat is now ON" */
  /* +0x1A4 combat_target */ int combat_target;        /* 1a4 the monster in the room under attack, or -1 */
};
typedef char wld_player_size[sizeof(struct wld_player) == 0x1a8 ? 1 : -1];

/* A monster of the table at monster_catalog; the first 100 bytes of a record of WLD2MNST.DAT. */
struct wld_monster {
  /* +0x00 name */ char name[32];
  /* +0x20 hits */ int hits;                 /* 20 "Enter monsters hit points" */
  /* +0x24 armor_class */ int armor_class;          /* 24 "Enter the monsters armor class" */
  /* +0x28 damage */ int damage;               /* 28 the most its special attack does */
  /* +0x2C attack */ char attack[20];          /* 2c "Enter the monsters special attack" */
  /* +0x40 alignment */ int alignment;            /* 40 1 good, 2 neutral, 3 chaotic */
  /* +0x44 experience */ int experience;           /* 44 what killing it gives */
  /* +0x48 gold */ int gold;                 /* 48 the most it holds */
  /* +0x4C items */ int items[6];             /* 4c the item numbers it carries */
};
typedef char wld_monster_size[sizeof(struct wld_monster) == 100 ? 1 : -1];

/* An item of the table at item_catalog; cache_item_record fills it from struct wld_item_record. */
struct wld_item {
  /* +0x00 name */ char name[32];
  /* +0x20 charges */ int charges;              /* 20 -1: without limit */
  /* +0x24 damage */ int damage;               /* 24 damage of a weapon, protection of armor */
  /* +0x28 kind */ int kind;                 /* 28 1 weapon, 2 armor, 3 other */
  /* +0x2C value */ int value;                /* 2c in gold pieces */
  /* +0x30 attribute */ int attribute;            /* 30 0-15, the menu of message ITED13 */
  /* +0x34 invoked_by */ int invoked_by;           /* 34 1 drink, 2 eat, 3 concentrate, 4 rub, 5 use */
  /* +0x38 becomes */ int becomes;              /* 38 without charges: 0 it stays, -1 it goes, else the item it becomes */
  /* +0x3C modifier */ int modifier;             /* 3c change of a statistic, or the duration of an effect */
  /* +0x40 no_mage */ int no_mage;              /* 40 1: the class cannot use it */
  /* +0x44 no_cleric */ int no_cleric;            /* 44 */
  /* +0x48 no_druid */ int no_druid;             /* 48 */
  /* +0x4C no_ranger */ int no_ranger;            /* 4c */
  /* +0x50 no_thief */ int no_thief;             /* 50 */
  /* +0x54 no_warrior */ int no_warrior;           /* 54 */
};
typedef char wld_item_size[sizeof(struct wld_item) == 88 ? 1 : -1];

/* A record of WLD2ITEM.DAT, 0x2e8 bytes; one for each line at item_records. */
struct wld_item_record {
  /* +0x00 name */ char name[32];
  /* +0x20 charges, +0x24 damage, +0x28 kind, +0x2C value */ int charges, damage, kind, value;
  /* +0x30 number */ int number;               /* 30 its place in the table */
  /* +0x34 attribute, +0x38 invoked_by, +0x3C becomes, +0x40 modifier */ int attribute, invoked_by, becomes, modifier;
  /* +0x44 destination */ char destination[12];     /* 44 the room a teleport leads to */
  /* +0x50 no_mage, +0x54 no_cleric, +0x58 no_druid, +0x5C no_ranger, +0x60 no_thief, +0x64 no_warrior */ int no_mage, no_cleric, no_druid, no_ranger, no_thief, no_warrior;
  /* +0x68 description */ char description[0x280];  /* 68 */
};
typedef char wld_item_record_size[sizeof(struct wld_item_record) == 0x2e8 ? 1 : -1];

/* The start of the host's `struct user` (majorbbs.h of the Worldgroup 3 SDK). */
struct wld_user {
  /* +0x00 flags, +0x04 tckrst, +0x08 tckonl */ unsigned long flags, tckrst, tckonl;
  /* +0x0C baud */ long baud;
  /* +0x10 usrcls */ int usrcls;
  /* +0x14 keys */ int *keys;
  /* +0x18 state */ long state;               /* 18 the module in effect */
  /* +0x1C substt */ long substt;              /* 1c the module's own state */
};

/* WLD2ROOM.DAT, one complete room. Exit order is north, south, east, west, up, down. */
struct wld_room {
  /* +0x00 key */ char key[10];
  /* +0x0A exits */ char exits[6][10];
  /* +0x46 unk_0x46 */ char unk_0x46[2]; /* No caller reads these alignment bytes. */
  /* +0x48 monsters */ int monsters[6];
  /* +0x60 health */ int health[6];
  /* +0x78 monster_count */ int monster_count;
  /* +0x7C item_count */ int item_count;
  /* +0x80 items */ int items[6];
  /* +0x98 charges */ int charges[6];
  /* +0xB0 terrain */ char terrain[4];
  /* +0xB4 exit_requirements */ int exit_requirements[6];
  /* +0xCC respawn_time */ int respawn_time;
  /* +0xD0 respawn_monster */ int respawn_monster;
  /* +0xD4 respawn_interval */ int respawn_interval;
  /* +0xD8 script_interval */ int script_interval;
  /* +0xDC script_time */ int script_time;
  /* +0xE0 timer_script */ char timer_script[13];
  /* +0xED action_script */ char action_script[13];
  /* +0xFA entry_script */ char entry_script[13];
  /* +0x107 description */ char description[900];
  /* +0x48B unk_0x48b */ char unk_0x48b; /* No caller reads this alignment byte. */
  /* +0x48C action_script_enabled */ int action_script_enabled;
  /* +0x490 entry_script_enabled */ int entry_script_enabled;
};
typedef char wld_room_size[sizeof(struct wld_room) == 0x494 ? 1 : -1];

/* Some recovered ABIs accept either record kind through the same pointer type.
   Named alternatives retain that ABI without disguising field access as dword indexing. */
union wld_record_view {
  /* +0x00 player */ struct wld_player player;
  /* +0x00 room */ struct wld_room room;
  /* +0x00 item */ struct wld_item_record item;
  /* +0x00 user */ struct wld_user user;
  /* +0x00 text */ char text[0x494];
};
