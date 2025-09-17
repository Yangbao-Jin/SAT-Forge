# forgeapp/admin.py

# forgeapp/admin.py
from django.contrib import admin
from .models import Question, Asset


class AssetInline(admin.TabularInline):
    model = Asset
    extra = 0
    fields = ("kind", "role", "position", "file_path", "description")
    readonly_fields = ()


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("qid", "subject", "domain", "q_format", "difficulty", "set_id", "created_at")
    list_filter = ("subject", "domain", "q_format", "difficulty", "set_id", "created_at")
    search_fields = ("qid", "question", "set_id")
    inlines = [AssetInline]
    readonly_fields = ()


@admin.register(Asset)   # ← 单独注册，左侧就会出现 “Assets”
class AssetAdmin(admin.ModelAdmin):
    list_display = ("id", "question", "kind", "role", "position")
    list_filter = ("kind", "role")
    search_fields = ("question__qid", "description", "file_path")





'''from django.contrib import admin
from .models import Question, Asset


class AssetInline(admin.TabularInline):
    model = Asset
    extra = 0
    fields = ("kind", "role", "position", "file_path", "description")
    readonly_fields = ()


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("qid", "subject", "domain", "q_format", "difficulty", "set_id", "created_at")
    list_filter = ("subject", "domain", "q_format", "difficulty", "set_id", "created_at")
    search_fields = ("qid", "question", "set_id")
    inlines = [AssetInline]
    readonly_fields = ()
'''