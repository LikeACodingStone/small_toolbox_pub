package com.qmedia.weblink;

/** The built-in link icons: Material Icons by Google, Apache License 2.0. */
final class Icons {
    /** One icon. The id is what gets saved with a link, so never change it. */
    static final class Icon {
        final String id;
        final String label;
        final int drawable;

        Icon(String id, String label, int drawable) {
            this.id = id;
            this.label = label;
            this.drawable = drawable;
        }
    }

    static final class Group {
        final String name;
        final Icon[] icons;

        Group(String name, Icon... icons) {
            this.name = name;
            this.icons = icons;
        }
    }

    static final Group[] GROUPS = {
            new Group("Everyday",
                    new Icon("home", "Home", R.drawable.link_home),
                    new Icon("star", "Star", R.drawable.link_star),
                    new Icon("favorite", "Heart", R.drawable.link_favorite),
                    new Icon("bookmark", "Bookmark", R.drawable.link_bookmark),
                    new Icon("public", "Globe", R.drawable.link_public),
                    new Icon("search", "Search", R.drawable.link_search),
                    new Icon("notifications", "Notifications", R.drawable.link_notifications),
                    new Icon("lightbulb", "Lightbulb", R.drawable.link_lightbulb),
                    new Icon("key", "Key", R.drawable.link_key),
                    new Icon("lock", "Lock", R.drawable.link_lock)),
            new Group("People",
                    new Icon("mail", "Mail", R.drawable.link_mail),
                    new Icon("chat", "Chat", R.drawable.link_chat),
                    new Icon("forum", "Forum", R.drawable.link_forum),
                    new Icon("call", "Phone", R.drawable.link_call),
                    new Icon("person", "Person", R.drawable.link_person),
                    new Icon("group", "Group", R.drawable.link_group),
                    new Icon("alternate_email", "At sign", R.drawable.link_alternate_email),
                    new Icon("send", "Send", R.drawable.link_send),
                    new Icon("campaign", "Megaphone", R.drawable.link_campaign),
                    new Icon("contacts", "Contacts", R.drawable.link_contacts)),
            new Group("Media",
                    new Icon("play_circle", "Play", R.drawable.link_play_circle),
                    new Icon("music_note", "Music note", R.drawable.link_music_note),
                    new Icon("headphones", "Headphones", R.drawable.link_headphones),
                    new Icon("movie", "Movie", R.drawable.link_movie),
                    new Icon("tv", "Tv", R.drawable.link_tv),
                    new Icon("radio", "Radio", R.drawable.link_radio),
                    new Icon("mic", "Microphone", R.drawable.link_mic),
                    new Icon("photo_camera", "Camera", R.drawable.link_photo_camera),
                    new Icon("image", "Image", R.drawable.link_image),
                    new Icon("podcasts", "Podcasts", R.drawable.link_podcasts)),
            new Group("Reading and study",
                    new Icon("menu_book", "Book", R.drawable.link_menu_book),
                    new Icon("school", "School", R.drawable.link_school),
                    new Icon("article", "Article", R.drawable.link_article),
                    new Icon("newspaper", "Newspaper", R.drawable.link_newspaper),
                    new Icon("translate", "Translate", R.drawable.link_translate),
                    new Icon("library_books", "Library", R.drawable.link_library_books),
                    new Icon("auto_stories", "Open book", R.drawable.link_auto_stories),
                    new Icon("quiz", "Quiz", R.drawable.link_quiz),
                    new Icon("edit", "Edit", R.drawable.link_edit),
                    new Icon("history_edu", "Writing", R.drawable.link_history_edu)),
            new Group("Work",
                    new Icon("work", "Work", R.drawable.link_work),
                    new Icon("calendar_month", "Calendar", R.drawable.link_calendar_month),
                    new Icon("event", "Date", R.drawable.link_event),
                    new Icon("description", "Document", R.drawable.link_description),
                    new Icon("folder", "Folder", R.drawable.link_folder),
                    new Icon("cloud", "Cloud", R.drawable.link_cloud),
                    new Icon("print", "Print", R.drawable.link_print),
                    new Icon("bar_chart", "Bar chart", R.drawable.link_bar_chart),
                    new Icon("task_alt", "Done", R.drawable.link_task_alt),
                    new Icon("schedule", "Clock", R.drawable.link_schedule)),
            new Group("Money and shopping",
                    new Icon("shopping_cart", "Shopping cart", R.drawable.link_shopping_cart),
                    new Icon("shopping_bag", "Shopping bag", R.drawable.link_shopping_bag),
                    new Icon("store", "Store", R.drawable.link_store),
                    new Icon("credit_card", "Credit card", R.drawable.link_credit_card),
                    new Icon("account_balance", "Bank", R.drawable.link_account_balance),
                    new Icon("savings", "Savings", R.drawable.link_savings),
                    new Icon("receipt_long", "Receipt", R.drawable.link_receipt_long),
                    new Icon("sell", "Price tag", R.drawable.link_sell),
                    new Icon("redeem", "Gift", R.drawable.link_redeem),
                    new Icon("payments", "Payments", R.drawable.link_payments)),
            new Group("Travel",
                    new Icon("map", "Map", R.drawable.link_map),
                    new Icon("place", "Pin", R.drawable.link_place),
                    new Icon("directions_car", "Car", R.drawable.link_directions_car),
                    new Icon("train", "Train", R.drawable.link_train),
                    new Icon("flight", "Plane", R.drawable.link_flight),
                    new Icon("directions_bus", "Bus", R.drawable.link_directions_bus),
                    new Icon("directions_bike", "Bike", R.drawable.link_directions_bike),
                    new Icon("hotel", "Hotel", R.drawable.link_hotel),
                    new Icon("luggage", "Luggage", R.drawable.link_luggage),
                    new Icon("explore", "Compass", R.drawable.link_explore)),
            new Group("Food and home",
                    new Icon("restaurant", "Restaurant", R.drawable.link_restaurant),
                    new Icon("local_cafe", "Coffee", R.drawable.link_local_cafe),
                    new Icon("ramen_dining", "Noodles", R.drawable.link_ramen_dining),
                    new Icon("local_bar", "Drinks", R.drawable.link_local_bar),
                    new Icon("cake", "Cake", R.drawable.link_cake),
                    new Icon("local_pizza", "Pizza", R.drawable.link_local_pizza),
                    new Icon("chair", "Chair", R.drawable.link_chair),
                    new Icon("kitchen", "Fridge", R.drawable.link_kitchen),
                    new Icon("local_laundry_service", "Laundry", R.drawable.link_local_laundry_service),
                    new Icon("shower", "Shower", R.drawable.link_shower)),
            new Group("Health and nature",
                    new Icon("fitness_center", "Gym", R.drawable.link_fitness_center),
                    new Icon("sports_soccer", "Football", R.drawable.link_sports_soccer),
                    new Icon("directions_run", "Running", R.drawable.link_directions_run),
                    new Icon("self_improvement", "Yoga", R.drawable.link_self_improvement),
                    new Icon("medical_services", "Medical", R.drawable.link_medical_services),
                    new Icon("monitor_heart", "Heart rate", R.drawable.link_monitor_heart),
                    new Icon("wb_sunny", "Sun", R.drawable.link_wb_sunny),
                    new Icon("umbrella", "Umbrella", R.drawable.link_umbrella),
                    new Icon("pets", "Paw", R.drawable.link_pets),
                    new Icon("park", "Tree", R.drawable.link_park)),
            new Group("Tech and games",
                    new Icon("code", "Code", R.drawable.link_code),
                    new Icon("terminal", "Terminal", R.drawable.link_terminal),
                    new Icon("computer", "Computer", R.drawable.link_computer),
                    new Icon("smartphone", "Smartphone", R.drawable.link_smartphone),
                    new Icon("wifi", "Wifi", R.drawable.link_wifi),
                    new Icon("smart_toy", "Robot", R.drawable.link_smart_toy),
                    new Icon("sports_esports", "Games", R.drawable.link_sports_esports),
                    new Icon("extension", "Puzzle", R.drawable.link_extension),
                    new Icon("download", "Download", R.drawable.link_download),
                    new Icon("settings", "Settings", R.drawable.link_settings)),
    };

    private Icons() {}

    /** The icon with this id, or null when the link shows its first letter. */
    static Icon find(String id) {
        for (Group group : GROUPS) {
            for (Icon icon : group.icons) {
                if (icon.id.equals(id)) return icon;
            }
        }
        return null;
    }
}
